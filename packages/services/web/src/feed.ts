// How services' page and summary block read their data: `/api/rows` first, then each
// event of the topic `rows`, which carries the same value; the projects list for the add
// form; and an act's status route while its job runs. Every answer that isn't a readable
// 200 maps to a state. The shapes are the routes' own, as services' page server declares
// them. No DOM and no Lit here, so the Node tests drive it with a stubbed `read`.
//
// On the phone the gateway sends every text the page server marks `redact` as null (a
// verdict's reason and fix, the supervisor's detail, a command line, an act's lines), and
// every path as a handle. Unit display words, the switch label and the supervisor's
// schedule text also read as a string or null here.

import type { ApiResult } from "/m/ui/client.js";

import type { Ends } from "./acts-model.ts";
import type { Approve, One, PutBack, Restarted, Run } from "./opened-model.ts";

/** A verdict's states, best first. */
export const VERDICTS = ["ok", "warn", "fail", "off"] as const;
export type VerdictState = (typeof VERDICTS)[number];

/** A row's verdict. `unknown` is true for a `warn` given because a value couldn't be
 * read. `cause` is one word for the case that gave it (services' README lists them), or
 * null; services may add words, so a reader treats one it doesn't name as null. */
export interface Verdict {
  state: VerdictState;
  reason: string | null;
  fix: string | null;
  unknown: boolean;
  cause: string | null;
}

/** A timer's last run: a few words (`ok`, `exit 1`, ...), when, and the exit code its
 * gate line gives (null when the supervisor gave the result). */
export interface LastRun {
  failed: boolean;
  text: string | null;
  at: string | null;
  exit: number | null;
}

/** A running daemon's last health check: its state, its first line, and when the check
 * ran (UTC, null when not known). */
export interface Checked {
  state: string;
  line: string | null;
  at: string | null;
}

/** A timer whose last run failed: how many of its newest runs failed in a row, when the
 * oldest of them ran, and whether they all exited with one code. */
export interface Streak {
  count: number;
  since: string | null;
  same_exit: boolean;
}

/** A timer's schedule as declared: `every` (`5m`, `1h`), or `at` (`HH:MM` times) on
 * `days` (`mon` ... `sun`); each null when not declared. */
export interface Timing {
  every: string | null;
  at: string[] | null;
  days: string[] | null;
}

/** An adopted timer's schedule, with the supervisor's original text when it cannot
 * be expressed as declared timing. */
export interface AdoptedSchedule extends Timing {
  text: string | null;
}

/** A row's approval: `state` one of services' approval states (`none`, `waiting`,
 * `declined`, `approved`, `running without approval`, `changed since approved`, `ended`;
 * services may add more), `reason` why it ended or changed, and the waiting request's id
 * and digest, each null when none waits. */
export interface Approval {
  state: string;
  reason: string | null;
  request: string | null;
  digest: string | null;
}

/** One row, as `/api/rows` gives it. */
export interface Row {
  /** `<module>/<name>`; a user row's module is `services`. */
  id: string;
  module: string;
  name: string;
  needed_by: string | null;
  form: "module" | "written" | "adopted";
  kind: "daemon" | "timer" | "triggered";
  doc: string | null;
  project: string | null;
  purpose: string | null;
  launches_session: boolean;
  /** Its on/off, null when it can't be read. */
  flag: boolean | null;
  /** The settings key that is its on/off; null for the store's own flag. */
  switch: string | null;
  /** False for a module unit that declares no switch: it can be stopped, not turned off. */
  has_switch: boolean;
  verdict: Verdict;
  /** The supervisor's word, null when it wasn't read. */
  state: string | null;
  enabled: boolean | null;
  pid: number | null;
  /** UTC, ISO 8601 with `Z`. */
  since: string | null;
  /** When a daemon that is not running last stopped, UTC; null when not known. */
  ended: string | null;
  /** The code a daemon's last process exited with; null when not known. */
  exit: number | null;
  /** When a timer that will fire fires next, UTC; null when not known. */
  next_run: string | null;
  detail: string | null;
  last_run: LastRun | null;
  checked: Checked | null;
  /** On a timer whose last run failed: its run of failed runs. */
  streak: Streak | null;
  /** A written or module timer's schedule as declared; null for a daemon and an adopted
   * timer. */
  timing: Timing | null;
  title: string | null;
  /** True on slots' server only: its stop and restart end what runs in the slots. */
  ends_slots: boolean;
  /** True for a module row whose module has settings. */
  has_settings: boolean;
  argv: (string | null)[] | null;
  cwd: string | null;
  unit: string | null;
  schedule: string | null;
  health: (string | null)[] | null;
  /** When a daemon was stopped by hand, UTC. */
  stopped: string | null;
  removing: boolean;
  platform: string | null;
  /** True for an adopted Linux timer: services' small file (its drop-in) sits beside its
   * service, and Remove takes it away. */
  wrapped: boolean;
  /** Its approval; null for a row with no on and off of its own. */
  approval: Approval | null;
}

/** The name Services shows for a row, including an optional title from its module. */
export function serviceName(row: Row): string {
  return row.title || row.name;
}

/** A module whose run-time declarations failed. */
export interface Problem {
  module: string;
  reason: string | null;
}

/** `/api/rows`, and each event of the topic `rows`. */
export interface Rows {
  /** `up`, or `error` when the store can't be read; `detail` says why. */
  state: "up" | "error";
  detail: string | null;
  /** When this read asked the supervisor, UTC; null on an error. */
  at: string | null;
  rows: Row[];
  problems: Problem[];
  /** False when times are shown in a zone other than the machine's own, which a timer's
   * schedule runs in; true when the answer doesn't say. */
  in_machine_zone: boolean;
}

export interface Project {
  key: string;
  root: string;
}

/** `/api/projects`: the projects a row can name, or why there are none. */
export interface Projects {
  projects: Project[];
  reason: string | null;
}

export const JOB_STATES = ["running", "done", "failed", "refused", "unknown"] as const;
export type JobState = (typeof JOB_STATES)[number];

/** `/api/status`: what an act came to. */
export interface Status {
  job: string;
  act: string | null;
  id: string | null;
  state: JobState;
  /** The verb's exit code once the job has ended. */
  code: number | null;
  lines: (string | null)[];
  fix: string | null;
}

/** A request that gave no readable value. */
export interface Failure {
  /** The answer's status: 0 when no answer came, 200 for a body that can't be read. */
  status: number;
  /** One line saying what went wrong. */
  why: string;
  /** The answer's own line (its `refused`, `conflict` or `error`), when it gave one. */
  said: string | null;
}

/** How many times a 503 (the page server's in-flight cap) is read again, 1 s apart. */
export const RETRIES = 3;
export const RETRY_MS = 1000;

// -- the shapes ---------------------------------------------------------------------------

type Obj = Record<string, unknown>;

const FORMS: ReadonlySet<string> = new Set(["module", "written", "adopted"]);
const KINDS: ReadonlySet<string> = new Set(["daemon", "timer", "triggered"]);
const VERDICT_SET: ReadonlySet<string> = new Set(VERDICTS);
const JOB_SET: ReadonlySet<string> = new Set(JOB_STATES);

const isObj = (value: unknown): value is Obj =>
  typeof value === "object" && value !== null && !Array.isArray(value);
const isStr = (value: unknown): value is string => typeof value === "string";
const isStrOrNull = (value: unknown): value is string | null => value === null || isStr(value);
const isBool = (value: unknown): value is boolean => typeof value === "boolean";
const isBoolOrNull = (value: unknown): value is boolean | null => value === null || isBool(value);
const isIntOrNull = (value: unknown): value is number | null => value === null || Number.isInteger(value);
const isWords = (value: unknown): value is (string | null)[] | null =>
  value === null || (Array.isArray(value) && value.every(isStrOrNull));

function verdictOf(value: unknown): Verdict | null {
  if (!isObj(value) || !isStr(value.state) || !VERDICT_SET.has(value.state)
      || !isStrOrNull(value.reason) || !isStrOrNull(value.fix) || !isBool(value.unknown)
      || !isStrOrNull(value.cause)) return null;
  return { state: value.state as VerdictState, reason: value.reason, fix: value.fix, unknown: value.unknown,
           cause: value.cause };
}

function lastRunOf(value: unknown): LastRun | null | undefined {
  if (value === null) return null;
  if (!isObj(value) || !isBool(value.failed) || !isStrOrNull(value.text) || !isStrOrNull(value.at)
      || !isIntOrNull(value.exit)) return undefined;
  return { failed: value.failed, text: value.text, at: value.at, exit: value.exit };
}

function checkedOf(value: unknown): Checked | null | undefined {
  if (value === null) return null;
  if (!isObj(value) || !isStr(value.state) || !isStrOrNull(value.line) || !isStrOrNull(value.at)) return undefined;
  return { state: value.state, line: value.line, at: value.at };
}

function streakOf(value: unknown): Streak | null | undefined {
  if (value === null) return null;
  if (!isObj(value) || !Number.isInteger(value.count) || !isStrOrNull(value.since)
      || !isBool(value.same_exit)) return undefined;
  return { count: value.count as number, since: value.since, same_exit: value.same_exit };
}

const isTexts = (value: unknown): value is string[] | null =>
  value === null || (Array.isArray(value) && value.every(isStr));

function timingOf(value: unknown): Timing | null | undefined {
  if (value === null) return null;
  if (!isObj(value) || !isStrOrNull(value.every) || !isTexts(value.at) || !isTexts(value.days)) return undefined;
  return { every: value.every, at: value.at === null ? null : [...value.at],
           days: value.days === null ? null : [...value.days] };
}

/** A detail route's adopted timer schedule. Absence reads as null. */
export function adoptedScheduleOf(value: unknown): AdoptedSchedule | null | undefined {
  if (value === null || value === undefined) return null;
  if (!isObj(value) || !isStrOrNull(value.text)) return undefined;
  const timing = timingOf(value);
  return timing ? { ...timing, text: value.text } : undefined;
}

function approvalOf(value: unknown): Approval | null | undefined {
  if (value === null || value === undefined) return null;
  if (!isObj(value) || !isStr(value.state) || !isStrOrNull(value.reason) || !isStrOrNull(value.request)
      || !isStrOrNull(value.digest)) return undefined;
  return { state: value.state, reason: value.reason, request: value.request, digest: value.digest };
}

/** One row, or null when it isn't one. */
export function parseRow(value: unknown): Row | null {
  if (!isObj(value)) return null;
  const v = value;
  const verdict = verdictOf(v.verdict);
  const last = lastRunOf(v.last_run);
  const checked = checkedOf(v.checked);
  const streak = streakOf(v.streak);
  const timing = timingOf(v.timing);
  const approval = approvalOf(v.approval);
  const neededBy = v.needed_by ?? null;
  const purpose = v.purpose ?? null;
  const title = v.title ?? null;
  if (approval === undefined || !isStr(v.id) || !isStr(v.module) || !isStr(v.name) || !isStr(v.form) || !FORMS.has(v.form)
      || !isStr(v.kind) || !KINDS.has(v.kind) || !isStrOrNull(v.doc) || !isStrOrNull(v.project)
      || !isStrOrNull(neededBy) || !isStrOrNull(purpose) || !isStrOrNull(title)
      || !isBool(v.launches_session) || !isBoolOrNull(v.flag) || !isStrOrNull(v.switch)
      || !isBool(v.has_switch) || verdict === null || !isStrOrNull(v.state) || !isBoolOrNull(v.enabled)
      || !isIntOrNull(v.pid) || !isStrOrNull(v.since) || !isStrOrNull(v.detail) || last === undefined
      || !isStrOrNull(v.ended ?? null) || !isIntOrNull(v.exit ?? null) || !isStrOrNull(v.next_run ?? null)
      || checked === undefined || streak === undefined || timing === undefined
      || !isBool(v.ends_slots) || !isBool(v.has_settings) || !isWords(v.argv) || !isStrOrNull(v.cwd) || !isStrOrNull(v.unit)
      || !isStrOrNull(v.schedule) || !isWords(v.health) || !isStrOrNull(v.stopped)
      || !isBool(v.removing) || !isStrOrNull(v.platform) || !isBool(v.wrapped)) return null;
  return {
    id: v.id, module: v.module, name: v.name, form: v.form as Row["form"], kind: v.kind as Row["kind"],
    doc: v.doc, needed_by: neededBy, project: v.project, purpose, title, launches_session: v.launches_session, flag: v.flag,
    switch: v.switch, has_switch: v.has_switch, verdict, state: v.state, enabled: v.enabled,
    pid: v.pid, since: v.since, ended: (v.ended ?? null) as string | null, exit: (v.exit ?? null) as number | null,
    next_run: (v.next_run ?? null) as string | null, detail: v.detail, last_run: last, checked, streak, timing,
    ends_slots: v.ends_slots, has_settings: v.has_settings,
    argv: v.argv === null ? null : [...v.argv], cwd: v.cwd, unit: v.unit, schedule: v.schedule,
    health: v.health === null ? null : [...v.health], stopped: v.stopped, removing: v.removing,
    platform: v.platform, wrapped: v.wrapped, approval,
  };
}

/** `/api/rows`' value, or a `rows` event's, or null when it isn't one. A row that can't
 * be read makes the whole value unreadable, so no row is ever left out unseen. */
export function parseRows(data: unknown): Rows | null {
  if (!isObj(data) || (data.state !== "up" && data.state !== "error") || !isStrOrNull(data.detail)
      || !isStrOrNull(data.at) || !Array.isArray(data.rows) || !Array.isArray(data.problems)
      || (data.in_machine_zone !== undefined && !isBool(data.in_machine_zone))) return null;
  const rows: Row[] = [];
  for (const item of data.rows) {
    const row = parseRow(item);
    if (row === null) return null;
    rows.push(row);
  }
  const problems: Problem[] = [];
  for (const item of data.problems) {
    if (!isObj(item) || !isStr(item.module) || !isStrOrNull(item.reason)) return null;
    problems.push({ module: item.module, reason: item.reason });
  }
  return { state: data.state, detail: data.detail, at: data.at, rows, problems,
           in_machine_zone: data.in_machine_zone !== false };
}

/** `/api/projects`' value, or null when it isn't one. */
export function parseProjects(data: unknown): Projects | null {
  if (!isObj(data) || !Array.isArray(data.projects) || !isStrOrNull(data.reason)) return null;
  const projects: Project[] = [];
  for (const item of data.projects) {
    if (!isObj(item) || !isStr(item.key) || !isStr(item.root)) return null;
    projects.push({ key: item.key, root: item.root });
  }
  return { projects, reason: data.reason };
}

/** `/api/status`' value, or null when it isn't one. */
export function parseStatus(data: unknown): Status | null {
  if (!isObj(data) || !isStr(data.job) || !isStrOrNull(data.act) || !isStrOrNull(data.id)
      || !isStr(data.state) || !JOB_SET.has(data.state) || !isIntOrNull(data.code)
      || !Array.isArray(data.lines) || !data.lines.every(isStrOrNull) || !isStrOrNull(data.fix)) return null;
  return { job: data.job, act: data.act, id: data.id, state: data.state as JobState, code: data.code,
           lines: [...data.lines], fix: data.fix };
}

const isNum = (value: unknown): value is number => typeof value === "number" && Number.isFinite(value);

function runOf(value: unknown): Run | null {
  if (!isObj(value) || !isStrOrNull(value.at) || !isStrOrNull(value.result) || !isIntOrNull(value.exit)
      || !(value.seconds === null || isNum(value.seconds))) return null;
  return { at: value.at, result: value.result, exit: value.exit, seconds: value.seconds };
}

function approveOf(value: unknown): Approve | null | undefined {
  if (value === null || value === undefined) return null;
  if (!isObj(value) || !(value.block === null || (Array.isArray(value.block) && value.block.every(isStr)))
      || !isStrOrNull(value.code) || !isStrOrNull(value.request) || !isStrOrNull(value.digest)
      || !isStrOrNull(value.why)) return undefined;
  return { block: value.block === null ? null : [...value.block], code: value.code, request: value.request,
           digest: value.digest, why: value.why };
}

function putBackOf(value: unknown): PutBack | null | undefined {
  if (value === null || value === undefined) return null;
  if (!isObj(value) || !isStrOrNull(value.digest) || !isStrOrNull(value.why)
      || !Array.isArray(value.notes) || !value.notes.every(isStr)
      || !(value.lines === null || Array.isArray(value.lines))) return undefined;
  let lines: PutBack["lines"] = null;
  if (Array.isArray(value.lines)) {
    lines = [];
    for (const item of value.lines) {
      if (!isObj(item) || !isStr(item.file) || !isStr(item.text) || !isBool(item.goes) || !isBool(item.approved)) {
        return undefined;
      }
      lines.push({ file: item.file, text: item.text, goes: item.goes, approved: item.approved });
    }
  }
  return { digest: value.digest, lines, notes: [...value.notes], why: value.why };
}

function restartedOf(value: unknown): Restarted | null | undefined {
  if (value === null || value === undefined) return null;
  if (!isObj(value) || !isBool(value.ok) || !isStr(value.line)) return undefined;
  return { ok: value.ok, line: value.line };
}

/** `/api/row`'s value less its row, which the list already has, or null when it isn't
 * one. */
export function parseOne(data: unknown): One | null {
  if (!isObj(data) || parseRow(data.row) === null || !Array.isArray(data.runs) || !isStrOrNull(data.log)
      || !isStrOrNull(data.unit) || !Array.isArray(data.units) || !data.units.every(isStr)) return null;
  const runs: Run[] = [];
  for (const item of data.runs) {
    const run = runOf(item);
    if (run === null) return null;
    runs.push(run);
  }
  const t = data.today;
  if (t !== null && (!isObj(t) || !Number.isInteger(t.runs) || !Number.isInteger(t.failed) || !isBool(t.more))) return null;
  const today = t === null ? null : { runs: t.runs as number, failed: t.failed as number, more: t.more as boolean };
  const approve = approveOf(data.approve);
  if (approve === undefined) return null;
  const putBack = putBackOf(data.put_back);
  if (putBack === undefined) return null;
  const restarted = restartedOf(data.restarted);
  if (restarted === undefined) return null;
  const label = data.switch_label ?? null;
  const schedule = adoptedScheduleOf(data.adopted_schedule);
  if (!isStrOrNull(label) || schedule === undefined) return null;
  return { adopted_schedule: schedule, runs, log: data.log, unit: data.unit, units: [...data.units],
           today, approve, put_back: putBack, restarted, switch_label: label };
}

/** `/api/ends`' value, or null when it isn't one. Unread counts stay null, never 0. */
export function parseEnds(data: unknown): Ends | null {
  if (!isObj(data) || !isBool(data.read) || !isStrOrNull(data.why) || !isIntOrNull(data.open)
      || !isIntOrNull(data.jobs)) return null;
  let sessions: Ends["sessions"] = null;
  if (data.sessions !== null) {
    if (!Array.isArray(data.sessions)) return null;
    sessions = [];
    for (const item of data.sessions) {
      if (!isObj(item) || !Number.isInteger(item.slot) || !isStrOrNull(item.label)) return null;
      sessions.push({ slot: item.slot as number, label: item.label });
    }
  }
  return { read: data.read, why: data.why, sessions, open: data.open, jobs: data.jobs };
}

/** The text an answer gives: its `refused`, `conflict` or `error`. */
export function saidOf(data: unknown): string | null {
  if (!isObj(data)) return null;
  for (const name of ["refused", "conflict", "error"]) {
    const value = data[name];
    if (isStr(value) && value !== "") return value;
  }
  return null;
}

/** The status path an act's 202 or `confirm()` gave, relative to services' page
 * (`api/status?job=...`), or null when it isn't one. */
export function statusPathOf(status: unknown): string | null {
  if (!isStr(status)) return null;
  const match = /^\/?(api\/status\?job=[A-Za-z0-9_-]{1,64})$/.exec(status);
  return match ? match[1] : null;
}

// -- reading ------------------------------------------------------------------------------

/** The line a failure shows. */
export function failureWhy(status: number): string {
  if (status === 0) return "no answer from the shell";
  if (status === 200) return "services' page server sent an answer that can't be read";
  return `services' page server answered ${status}`;
}

type Wait = (ms: number) => Promise<void>;
const sleep: Wait = (ms) => new Promise((done) => setTimeout(done, ms));

/**
 * One route's data, kept current. `refresh()` reads the route; `topic()` takes a topic
 * event that carries the same value. `onChange` is called after every read and event.
 *
 * - A 200 with a readable body gives the value.
 * - A 503 is read again after 1 s, up to three times; then it is a failure.
 * - A 404 means the module went away while the page was open: `gone`.
 * - Every other answer (any other status, a network failure, a body that isn't JSON or
 *   isn't the route's shape) is a failure, and the last value is kept. A 422 is the
 *   route's refusal, and `said` holds its reason and fix.
 * - A topic event replaces the value at once while the last read succeeded; otherwise,
 *   or when the event can't be read, it reads the route again.
 * - `listener()` reads the route again for a subscription's first value, the one the
 *   server held, and passes each later one to `topic()`.
 */
export class Feed<V> {
  /** The last value read, or null before the first. */
  value: V | null = null;
  /** The last request's failure, null once a read succeeds. */
  failure: Failure | null = null;
  /** The route answered 404. */
  gone = false;
  /** No read has finished yet. */
  loading = true;
  /** A read is running. */
  reading = false;

  #read: () => Promise<ApiResult>;
  #parse: (data: unknown) => V | null;
  #onChange: () => void;
  #wait: Wait;
  #running: Promise<void> | null = null;
  #again = false;
  #closed = false;

  constructor(read: () => Promise<ApiResult>, parse: (data: unknown) => V | null,
              onChange: () => void, { wait = sleep }: { wait?: Wait } = {}) {
    this.#read = read;
    this.#parse = parse;
    this.#onChange = onChange;
    this.#wait = wait;
  }

  /** Stops every change: a later answer or event is dropped. */
  close(): void {
    this.#closed = true;
  }

  /** Reads the route; a call while a read runs makes one more read after it. */
  refresh(): Promise<void> {
    if (this.#running) {
      this.#again = true;
      return this.#running;
    }
    this.reading = true;
    this.#running = (async () => {
      try {
        do {
          this.#again = false;
          await this.#once();
        } while (this.#again && !this.#closed);
      } finally {
        this.#running = null;
        this.reading = false;
        if (!this.#closed) this.#onChange();
      }
    })();
    return this.#running;
  }

  /** The function to give `subscribe` after the first read. A subscription's first value
   * is the one the server held when its stream opened, which can be older than that read
   * (an act's change waits for the server's next poll), so it reads the route again; each
   * later value goes to `topic()`. */
  listener(): (data: unknown) => void {
    let first = true;
    return (data) => {
      if (!first) {
        this.topic(data);
        return;
      }
      first = false;
      if (!this.#closed) void this.refresh();
    };
  }

  /** One topic event. */
  topic(data: unknown): void {
    if (this.#closed) return;
    const value = this.#parse(data);
    if (value === null || this.loading || this.failure !== null || this.gone) {
      void this.refresh();
      return;
    }
    this.value = value;
    this.#onChange();
  }

  async #once(): Promise<void> {
    let answer = await this.#read();
    for (let tries = 0; answer.status === 503 && tries < RETRIES && !this.#closed; tries += 1) {
      await this.#wait(RETRY_MS);
      if (this.#closed) return;
      answer = await this.#read();
    }
    if (this.#closed) return;
    this.loading = false;
    const value = answer.status === 200 ? this.#parse(answer.data) : null;
    if (value !== null) {
      this.value = value;
      this.failure = null;
      this.gone = false;
    } else if (answer.status === 404) {
      this.gone = true;
      this.failure = null;
    } else {
      this.failure = { status: answer.status, why: failureWhy(answer.status), said: saidOf(answer.data) };
    }
  }
}
