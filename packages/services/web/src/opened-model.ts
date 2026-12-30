// The Services page's opened row, worked out with no DOM so the Node tests can read it:
// its labelled lines, each only when its fact is there, in the drawing's order. Every
// string here goes into the page as text.

import type { Ends } from "./acts-model.ts";
import { actsOf, inUse, SHELL, SHELL_STOP, SHELL_STOP_COMMAND } from "./acts-model.ts";
import type { When } from "./facts.ts";
import type { AdoptedSchedule, Row } from "./feed.ts";
import { JOIN, nextRunWords, rowFact, timeWords, timingWords } from "./list-model.ts";
import { runLaunch, showsLaunchFacts } from "./runs-model.ts";
import type { Launch } from "./runs-model.ts";

/** One run line of `/api/row`: when, its result, its exit code and how long it took. */
export interface Run {
  at: string | null;
  result: string | null;
  exit: number | null;
  seconds: number | null;
}

/** A timer's runs today, of the newest 500 run lines read. */
export interface Today {
  runs: number;
  failed: number;
  more: boolean;
}

/** What a press approves, from `/api/row`: the `block` the operator is asked, whole, line
 * by line, its `code`, the waiting request's id (null when none waits) and the `digest` a
 * press sends back. The four are null, with `why`, when the page has no person mark
 * (`mark`), nothing is left to approve (`approved`), the block can't be read (`unread`) or
 * is too long to show whole (`long`); services may add words. */
export interface Approve {
  block: string[] | null;
  code: string | null;
  request: string | null;
  digest: string | null;
  why: string | null;
}

/** One line of a daemon's files that a press of Put it back changes: in `file`, a line of
 * the person's own that goes (`goes`), or one Moxi wrote that comes back; `approved` when
 * it stands in the approved block too. */
export interface PutBackLine {
  file: string;
  text: string;
  goes: boolean;
  approved: boolean;
}

/** What a press of Put it back puts back, from `/api/row`: the `digest` the press sends
 * back, the `lines` it changes and the `notes` the row says beside them. `lines` and
 * `digest` are null, with `why`, when the page has no person mark (`mark`). */
export interface PutBack {
  digest: string | null;
  lines: PutBackLine[] | null;
  notes: string[];
  why: string | null;
}

/** How a launchd daemon's last detached restart went in this login, from `/api/row`:
 * `ok` whether it loaded the plist again, and the row's `line` of it. */
export interface Restarted {
  ok: boolean;
  line: string;
}

/** What only `/api/row` gives an opened row. */
export interface One {
  adopted_schedule: AdoptedSchedule | null;
  runs: Run[];
  log: string | null;
  unit: string | null;
  units: string[];
  today: Today | null;
  /** Null for a row with no on and off of its own. */
  approve: Approve | null;
  /** Null for a row with no Put it back. */
  put_back: PutBack | null;
  /** Null for a row with no detached restart to tell of. */
  restarted: Restarted | null;
  /** The plain words the row's switch's setting carries as its label; null for a row with
   * no switch, a setting with no label, and on the phone, where the gateway drops it. */
  switch_label: string | null;
}

/** One line under a labelled line. A string is the whole line. A run line is the run's
 * own words, then the session it launched when one is named. */
export interface RunMore {
  text: string;
  name: string;
  link: { text: string; module: string; route: string } | null;
  /** `, and N more`, or empty. */
  tail: string;
}

export type MoreLine = string | RunMore;

/** One labelled line: its label, its text, dim words after it, a command or path shown in
 * mono with `Copy`, and a link. */
export interface Line {
  label: string;
  text: string | null;
  dim?: string | null;
  mono?: string | null;
  /** The mono text has `Copy` beside it. */
  copy?: boolean;
  link?: { text: string; module: string; route: string } | null;
  /** More lines under it (the runs, the details). */
  more?: MoreLine[];
}

/** What the opened row is drawn against. */
export interface Opened {
  /** The desk's separate log read gave lines to show. */
  hasLog?: boolean;
  /** The phone: only the lines whose facts reach it. */
  phone: boolean;
  /** usage is installed: `Usage` links to its page. */
  usage: boolean;
  /** sessions is installed: a launched session's name links to its page. */
  sessions?: boolean;
  /** Launches read for the list. Null or absent: the runs name no session. */
  launches?: readonly Launch[] | null;
  /** The module page a Moxi row links to, when it has one; else `Modules`. */
  modulePage: string | null;
}

/** How often the page runs the user's own health check while it is open, in seconds. */
export const HEALTH_EVERY_S = 30;

const sentence = (text: string): string => `${text[0].toUpperCase()}${text.slice(1)}.`;

/** A run's length: `1.9 s`, `7 min 12 s`, `2 h 5 min`. */
export function lengthWords(seconds: number): string {
  if (seconds < 60) return `${Math.round(seconds * 10) / 10} s`;
  const whole = Math.round(seconds);
  const h = Math.floor(whole / 3600);
  const min = Math.floor((whole % 3600) / 60);
  const s = whole % 60;
  if (h) return min ? `${h} h ${min} min` : `${h} h`;
  return s ? `${min} min ${s} s` : `${min} min`;
}

/** One run line: `02:00 ok · 1.9 s`, `exit 1 · 12.4 s`, `held off by its switch`, `did not
 * start`. */
export function runWords(run: Run, when: When): string {
  const result = run.result === "off" ? "held off by its switch"
    : run.result === "paused" ? "paused, so nothing ran"
    : run.result === "not-started" ? "did not start"
      : run.result === "ran" ? (run.exit === 0 || run.exit === null ? "ok" : `exit ${run.exit}`)
        : "can't be read";
  const time = timeWords(run.at, when);
  const words = time === null ? result : `${time} ${result}`;
  return run.seconds !== null && run.result === "ran" ? `${words}${JOIN}${lengthWords(run.seconds)}` : words;
}

/** `Needs it` on slots' server: what runs in its slots, from `/api/ends`; null when it
 * couldn't be read. The phone gets the count alone. */
export function needsIt(ends: Ends | null, phone: boolean): string | null {
  if (ends === null || inUse(ends) === null) return null;
  if (inUse(ends) === 0) return "Nothing is running in its slots.";
  const sessions = ends.sessions!;
  const extra = [ends.open ? `${ends.open} open slot${ends.open === 1 ? "" : "s"}` : null,
                 ends.jobs ? `${ends.jobs} job${ends.jobs === 1 ? "" : "s"}` : null].filter(Boolean);
  const parts: string[] = [];
  if (sessions.length) {
    const n = sessions.length;
    const head = `${n} session${n === 1 ? " is" : "s are"} running in its slots`;
    parts.push(phone ? `${head}.`
      : `${head}: ${sessions.map((s) => (s.label ? `${s.label} in slot ${s.slot}` : `slot ${s.slot}`)).join(", ")}.`);
  }
  parts.push(["Stopping or restarting it ends them.", ...extra].join(JOIN));
  return parts.join(" ");
}

/** Whether the verdict's fix is one of the foot's acts (`moxi services start <id>`), so it
 * is not shown again as a command. */
function fixIsAct(row: Row, fix: string): boolean {
  const verb = /^moxi services (\S+) \S+$/.exec(fix)?.[1];
  if (verb === undefined) return false;
  return actsOf(row).foot.some((a) => a.body.act === verb);
}

/** A failed timer's next run as a sentence: `It runs again at 00:00.` today, `It runs
 * again tomorrow 00:00.` on another day. */
export function runsAgain(next: string): string {
  return /^\d/.test(next) ? `It runs again at ${next}.` : `It runs again ${next}.`;
}

function stateLine(row: Row, one: One | null, when: When, adopted: AdoptedSchedule | null): Line {
  const found = rowFact(row, when);
  const text = found.line !== null && found.rise === "fail" ? found.line : sentence(found.fact);
  const more: string[] = [];
  const checked = row.checked;
  if (row.form === "module" && checked !== null && checked.line !== null) {
    const at = timeWords(checked.at, when);
    more.push(checked.state === "ok" ? `healthy: ${checked.line}${at ? `, checked ${at}` : ""}` : checked.line);
  }
  if (row.kind === "timer") {
    const next = found.rise === "last-run" ? nextRunWords(row, when) : null;
    if (next !== null) more.push(runsAgain(next));
    const timing = timingWords(adopted ?? row.timing, when);
    if (timing !== null) more.push(`On schedule: ${timing}`);
    const today = one?.today ?? null;
    if (today !== null) {
      const runs = today.more ? "500+ runs today" : `${today.runs} run${today.runs === 1 ? "" : "s"} today`;
      more.push(`${runs}, ${today.failed ? `${today.failed} failed` : "none failed"}`);
    }
  }
  const fix = row.verdict.fix;
  const shows = (row.verdict.state === "fail" || row.verdict.state === "warn") && fix && !fixIsAct(row, fix);
  return { label: "State", text, dim: row.state === "active" && row.pid !== null ? `pid ${row.pid}` : null,
           mono: shows ? fix : null, copy: Boolean(shows), more };
}

/** The words for each approval state services gives; a state not here is shown as it
 * comes. */
export const APPROVAL_WORDS: Readonly<Record<string, string>> = {
  none: "not approved",
  waiting: "waiting for your approval",
  declined: "declined",
  approved: "approved",
  "running without approval": "running without your approval",
  "changed since approved": "changed since it was approved",
  ended: "ended",
  "not known": "not known",
};

/** The `Approval` line: the row's approval state and, dim, why it ended or changed. */
export function approvalLine(row: Row): Line | null {
  const held = row.approval;
  if (held === null) return null;
  return { label: "Approval", text: APPROVAL_WORDS[held.state] ?? held.state, dim: held.reason };
}

/** Why the page can't approve, word for word as services' page server refuses it. */
export const NO_MARK = "This page was signed in from a run that isn't the operator's own terminal. "
  + "Approving, declining and turning a timer on need a page opened with `moxi ui open` there.";
/** Why a block that can't be read has no Approve. */
export const BLOCK_UNREAD = "Moxi can't read what this row runs now, so it can't be approved here.";
/** Why a block too long to show whole has no Approve. */
export const BLOCK_LONG = "What this row runs is too long to show here whole, so it is approved at your own "
  + "terminal:";

/** What the opened row's approval part shows: the block a press approves, whole, and its
 * code; or the note that says why there is no Approve, with the command that approves at
 * the terminal where that is the way. Null when there is nothing to say: a row with no
 * approval of its own, one already approved, or one whose read hasn't answered. */
export interface Approving {
  block: string[] | null;
  code: string | null;
  note: string | null;
  command: string | null;
}

export function approving(row: Row, approve: Approve | null): Approving | null {
  if (row.approval === null || approve === null) return null;
  if (approve.block !== null && approve.digest !== null) {
    return { block: approve.block, code: approve.code, note: null, command: null };
  }
  if (approve.why === "mark") return { block: null, code: null, note: NO_MARK, command: null };
  if (approve.why === "unread") return { block: null, code: null, note: BLOCK_UNREAD, command: null };
  if (approve.why === "long") {
    const name = row.form === "module" ? row.id : row.name;
    return { block: null, code: null, note: BLOCK_LONG, command: `moxi services approve ${name}` };
  }
  return null;
}

/** Above the lines a press of Put it back changes. */
export const PUT_BACK_ASK = "Put it back makes it as Moxi wrote it again. A copy of each file is kept first, "
  + "and nothing is approved:";
/** Beside a line that goes and that the approved block holds too. */
export const YOU_APPROVED = "you approved this";

/** One file's lines in the put-back part: those that go, then those that come back. */
export interface PutBackFile {
  file: string;
  goes: { text: string; approved: boolean }[];
  back: string[];
}

/** What the opened row's put-back part shows: the lines a press changes, by file, and the
 * notes. Null for a row with none, and on a page with no person mark, where the approve
 * part already says why it can't act. */
export interface PuttingBack {
  files: PutBackFile[];
  notes: string[];
}

export function puttingBack(row: Row, putBack: PutBack | null): PuttingBack | null {
  if (row.approval === null || putBack === null) return null;
  if (putBack.lines === null || putBack.digest === null) return null;
  const files: PutBackFile[] = [];
  for (const line of putBack.lines) {
    let at = files.find((f) => f.file === line.file);
    if (at === undefined) {
      at = { file: line.file, goes: [], back: [] };
      files.push(at);
    }
    if (line.goes) at.goes.push({ text: line.text, approved: line.approved });
    else at.back.push(line.text);
  }
  return { files, notes: [...putBack.notes] };
}

/** An adopted Windows timer, a task Task Scheduler runs: what Moxi can know of it. */
export function adoptedTask(row: Row): boolean {
  return row.platform === "win32" && row.form === "adopted" && row.kind === "timer";
}

export const KNOWN = "Known";
export const NOT_KNOWN = "Not known";
export const TASK_KNOWN = "whether the task is enabled, when it last ran, and that run's result code";
export const TASK_NOT_KNOWN = "whether the program it started is still running, and what it printed: "
  + "Task Scheduler keeps neither.";
/** The advice under `Not known`, dim. */
export const TASK_JUDGED = "It is judged as a timer. If it is meant to keep running, remove it and adopt it again "
  + "as a program that keeps running; it is then judged by whether it runs.";

/** The opened row's lines, in the drawing's order, each only when its fact is there. */
export function openedLines(row: Row, one: One | null, ends: Ends | null, when: When, opened: Opened): Line[] {
  const lines: Line[] = [];
  const desk = !opened.phone;
  const mine = row.form !== "module";
  const purpose = row.purpose || row.doc;
  if (desk && purpose) lines.push({ label: "For", text: purpose });
  const adopted = desk && row.form === "adopted" && row.kind === "timer" ? one?.adopted_schedule ?? null : null;
  lines.push(stateLine(row, one, when, adopted));
  if (adopted?.text) lines.push({ label: "On schedule", text: null, mono: adopted.text });
  const approval = approvalLine(row);
  if (approval !== null) lines.push(approval);
  if (desk && mine && row.checked !== null && row.health !== null) {
    const ok = row.checked.state === "ok";
    const at = timeWords(row.checked.at, when);
    lines.push({ label: "Health", text: `${ok ? "ok" : "failing"}: ${row.checked.line ?? ""}`.trim(),
                 dim: [at ? `checked ${at}` : null, `your own check, run every ${HEALTH_EVERY_S} s while this page is open`]
                   .filter(Boolean).join(JOIN),
                 mono: row.health.every((w) => w !== null) ? row.health.join(" ") : null });
  }
  if (one !== null && one.runs.length) {
    const mine = opened.phone || !showsLaunchFacts(row) ? null
      : (opened.launches ?? []).filter((launch) => launch.runUnit === row.id);
    lines.push({
      label: "Last runs", text: null,
      more: one.runs.map((run, index, runs) => {
        const words = runWords(run, when);
        if (mine === null) return words;
        const named = runLaunch(run, mine, opened.sessions === true, runs[index + 1]?.at);
        return named === null ? words : { text: words, name: named.name, link: named.link, tail: named.tail };
      }).reverse(),
    });
  }
  if (row.launches_session) {
    lines.push({ label: "Usage", text: "Its runs launch agent sessions, so they spend usage",
                 link: opened.usage ? { text: "Usage", module: "usage", route: "" } : null });
  }
  if (row.ends_slots) {
    const text = needsIt(ends, opened.phone);
    if (text !== null) lines.push({ label: "Needs it", text });
  } else if (desk && row.kind === "daemon" && row.needed_by) {
    lines.push({ label: "Needs it", text: row.needed_by });
  }
  if (desk && (opened.hasLog || one?.log)) {
    lines.push({ label: "Log", text: null, mono: one?.log ?? null, copy: true });
  }
  if (desk && mine && row.argv !== null && row.argv.every((w) => w !== null)) {
    const on = row.flag === null ? null : !row.flag ? "off" : row.kind === "daemon" ? "on at login" : "on";
    lines.push({ label: "Command", text: null, mono: row.argv.join(" "),
                 dim: [row.kind === "daemon" ? "keeps running" : "on a schedule", on].filter(Boolean).join(JOIN),
                 more: row.cwd ? [`Folder ${row.cwd}`] : [] });
  }
  if (!mine && row.switch !== null) {
    // The setting's label leads at the desk, its key dim after it; the phone shows the key alone.
    const on = row.flag === null ? "can't be read" : row.flag ? "on" : "off";
    const named = desk ? one?.switch_label ?? null : null;
    lines.push({ label: "Switch", text: named === null ? on : `${named}: ${on}`, dim: row.switch,
                 link: { text: `Settings › ${row.module}`, module: "ui", route: `settings/${row.module}` } });
  }
  if (adoptedTask(row)) {
    lines.push({ label: KNOWN, text: TASK_KNOWN }, { label: NOT_KNOWN, text: TASK_NOT_KNOWN, more: [TASK_JUDGED] });
  }
  // ui's shell offers no Stop: stopping it closes this page, so it is done at the terminal.
  if (desk && row.id === SHELL) lines.push({ label: "Stop", text: SHELL_STOP, mono: SHELL_STOP_COMMAND, copy: true });
  const unit = one?.unit ?? null;
  if (unit !== null) {
    const how = row.kind === "triggered" ? "triggered; it runs when another unit's run ends"
      : row.form === "written" ? "a command you added; Moxi wrote the unit"
      : row.form === "adopted" ? "adopted; Moxi never writes its file"
        : row.has_switch ? `comes with ${row.module}`
          : `comes with ${row.module}${JOIN}on while ${row.module} is installed`;
    lines.push({ label: "Unit", text: null, mono: unit, copy: true, dim: how });
  }
  if (desk) {
    const more = [row.detail, row.verdict.reason, row.verdict.fix, row.id, ...(one?.units ?? [])]
      .filter((s): s is string => typeof s === "string" && s !== "");
    lines.push({ label: "Details", text: null, more: [...new Set(more)] });
  }
  return lines;
}

/** The links under a Moxi row's foot: its module's page, else `Modules`; `Settings ›
 * <module>` when the module has settings. */
export function footLinks(row: Row, opened: Opened): { text: string; module: string; route: string }[] {
  if (row.form !== "module") return [];
  const links = [opened.modulePage !== null
    ? { text: row.module, module: opened.modulePage, route: "" }
    : { text: "Modules", module: "ui", route: "modules" }];
  if (row.has_settings) links.push({ text: `Settings › ${row.module}`, module: "ui", route: `settings/${row.module}` });
  return links;
}
