// Pure data parsing and view helpers for the run queue block (`queue.ts`). No DOM and no
// Lit here, so Node tests can drive every rule directly.
//
// The page never sorts rotation entries or queued jobs: it displays them in the exact
// order `/api/queue` and the `queue` topic deliver from `queue list`, and never invents
// any usage number that usage's last answer did not give.

import type { Times } from "/m/ui/client.js";

import { boxRoute } from "../../../ui/web/src/box-address.ts";
import type { Refusal } from "./feed.ts";

/** usage's last room answer for one rotation entry. */
export interface QueueAnswer {
  has_room: boolean;
  wrap: boolean;
  reason: string;
  why: string;
  window: string | null;
  used_percent: number | null;
  room_at: string | null;
  room_expected: string | null;
  at: string | null;
}

/** What a lane's row says when it names no setup. */
export const NO_SETUP = "no setup";

/** The word before a lane's setup. */
export const SETUP_WORD = "setup";

/** The link to a lane's setup's side sheet. */
export const EDIT_SETUP = "Edit";

/** The line under the Rotation heading. */
export const LANES_UNLISTED = "Home doesn't list a setup a lane uses. To list one, set Listed to Yes in it.";

/** A lane's setup, as its row names it: `seat.NAME` or `project.NAME`, and the address under
 * Home of its side sheet. */
export interface LaneSetup {
  where: string;
  route: string;
}

/** The setup `entry`'s `preset` names, with the address of its side sheet
 * (`box/edit-seat/NAME` or `box/edit-preset/NAME`); null for an entry that names none, or
 * names one that is no seat or project preset. */
export function laneSetup(entry: { preset: string | null }): LaneSetup | null {
  const where = entry.preset ?? "";
  const dot = where.indexOf(".");
  const kind = dot < 0 ? "" : where.slice(0, dot);
  const name = dot < 0 ? "" : where.slice(dot + 1);
  if ((kind !== "seat" && kind !== "project") || name === "") return null;
  return { where, route: boxRoute(kind === "seat" ? "edit-seat" : "edit-preset", name) };
}

/** One rotation entry in rotation order, from `queue list`'s data. */
export interface QueueEntry {
  name: string;
  harness: string;
  in_rotation: boolean;
  preset: string | null;
  max_running: number;
  running: number;
  wall_clock_s: number;
  target: string;
  accepts: string[] | null;
  has_rule: boolean;
  pulled: boolean;
  answer: QueueAnswer | null;
  refused: string[];
  warnings: string[];
  wrap_marks_note: string | null;
}

/** One job in the run queue. A command job has harness `command` and its first three
 * quoted argv words in `summary`. `group` is `running`, `waiting` or `ended`. `count` is
 * what `queue list` prints of a running job's place in the command count, null where it
 * prints nothing; `watcher` is true for a job added with `--watcher`. */
export interface QueueJob {
  seq: number;
  job_id: string;
  group: "running" | "waiting" | "ended";
  state: string;
  reason: string | null;
  work: string;
  harness: string;
  harnesses: string[] | null;
  summary: string | null;
  cwd: string;
  entry: string | null;
  position: number | null;
  moved_first: boolean;
  model: string | null;
  run_harness: string | null;
  since: string | null;
  ends_by: string | null;
  bound_s: number | null;
  bound_from: string | null;
  request_id: string | null;
  session_id: string | null;
  ended_by_hand: boolean;
  created_at: string;
  updated_at: string;
  ended_at: string | null;
  notices: QueueNotice[];
  count: string | null;
  watcher: boolean;
}

/** The command count's numbers, as `queue list` reads them from the running command jobs. */
export interface QueueCounts {
  in_count: number;
  commands_max: number;
  counted_waiting: number;
  out: number;
  run_waits_max: number;
  wanting_in: number;
  watchers: number;
  watchers_max: number;
}

/** One terminal or hold notice of a queued job: its told state, owner and copy
 * outcomes, and whether it is resolved. */
export interface QueueNotice {
  kind: string;
  state: string;
  resolved: boolean;
  owner: { name?: string | null; state?: string | null };
  copies: { name: string; state: string }[];
}

/** The value of `/api/queue` and the `queue` topic. */
export interface QueueJobs {
  state: "up" | "error";
  detail: string | null;
  entries: QueueEntry[];
  presets_error: string | null;
  walked: number;
  jobs: QueueJob[];
  counts: QueueCounts | null;
}

export interface QueueSetting {
  name: string;
  value: string;
}

export interface QueueRun {
  n: number | null;
  request_id: string | null;
  session_id: string | null;
  entry: string | null;
  harness: string | null;
  model: string | null;
  target: string | null;
  bound_s: number | null;
  bound_from: string | null;
  ends_by: string | null;
  bound_words: string | null;
  outcome: string | null;
  end_reason: string | null;
  exit_status: string | null;
  ended_by_hand: boolean;
  run_log: string | null;
  handoff_path: string | null;
  handoff_first_line: string | null;
  handoff_note: string | null;
}

export interface QueueEvent {
  id: number;
  at: string;
  kind: string;
  line: string;
  detail: string;
}

export interface QueueJobDetail {
  seq: number;
  job_id: string;
  state: string;
  reason: string | null;
  work: string;
  harness: string;
  harnesses: string[] | null;
  chain: string;
  notify: string | null;
  cwd: string;
  actor: string;
  entry: string | null;
  created_at: string;
  updated_at: string;
  ended_at: string | null;
  position: number | null;
  walked: number;
  moved_first: boolean;
  first_rank: number | null;
  wall_clock_note: string;
  argv: string[] | null;
  settings: QueueSetting[];
  brief: string | null;
  runs: QueueRun[];
  events: QueueEvent[];
}

export interface QueueDetailAnswer {
  state: "up" | "error";
  detail: string | null;
  item: QueueJobDetail | null;
  refused: Refusal | null;
}

export interface QueuePlace {
  module: string;
  route: string;
  label: string;
}

export interface QueueActAnswer {
  refused: Refusal | null;
  lines: string[];
}

export interface QueueTickAnswer {
  refused: Refusal | null;
  outcome: string;
  enabled: boolean | null;
  lines: string[];
}

type Fields = Record<string, unknown>;

const ENDED_STATES = new Set(["done", "failed", "removed"]);
const RUNNING_STATES = new Set(["launching", "running"]);

function isTable(value: unknown): value is Fields {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function text(value: unknown): string | null {
  return typeof value === "string" ? value : null;
}

function texts(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((item): item is string => typeof item === "string") : [];
}

function intOrNull(value: unknown): number | null {
  return typeof value === "number" && Number.isInteger(value) ? value : null;
}

function numOrNull(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function parseRefusal(value: unknown): Refusal | null {
  if (!isTable(value) || typeof value.code !== "string" || typeof value.problem !== "string") return null;
  return {
    code: value.code,
    row: text(value.row),
    problem: value.problem,
    hint: text(value.hint) ?? "",
  };
}

function parseAnswer(value: unknown): QueueAnswer | null {
  if (!isTable(value)) return null;
  return {
    has_room: value.has_room === true,
    wrap: value.wrap === true,
    reason: text(value.reason) ?? "",
    why: text(value.why) ?? "",
    window: text(value.window),
    used_percent: numOrNull(value.used_percent),
    room_at: text(value.room_at),
    room_expected: text(value.room_expected),
    at: text(value.at),
  };
}

function parseEntry(value: unknown): QueueEntry | null {
  if (!isTable(value) || typeof value.name !== "string" || typeof value.harness !== "string") return null;
  return {
    name: value.name,
    harness: value.harness,
    in_rotation: value.in_rotation !== false,
    preset: text(value.preset),
    max_running: intOrNull(value.max_running) ?? 1,
    running: intOrNull(value.running) ?? 0,
    wall_clock_s: intOrNull(value.wall_clock_s) ?? 14400,
    target: text(value.target) ?? "headless",
    accepts: Array.isArray(value.accepts) ? texts(value.accepts) : null,
    has_rule: value.has_rule === true,
    pulled: value.pulled === true,
    answer: parseAnswer(value.answer),
    refused: texts(value.refused),
    warnings: texts(value.warnings),
    wrap_marks_note: text(value.wrap_marks_note),
  };
}

function groupOf(rawGroup: unknown, state: string): "running" | "waiting" | "ended" {
  if (rawGroup === "running" || rawGroup === "waiting" || rawGroup === "ended") return rawGroup;
  if (RUNNING_STATES.has(state)) return "running";
  if (ENDED_STATES.has(state)) return "ended";
  return "waiting";
}

function parseNotice(value: unknown): QueueNotice | null {
  if (!isTable(value) || typeof value.kind !== "string" || typeof value.state !== "string") return null;
  const owner = isTable(value.owner) ? value.owner : {};
  const copies = Array.isArray(value.copies) ? value.copies : [];
  return {
    kind: value.kind,
    state: value.state,
    resolved: value.resolved === true,
    owner: { name: text(owner.name), state: text(owner.state) },
    copies: copies.flatMap((copy) => isTable(copy) && typeof copy.name === "string"
      && typeof copy.state === "string" ? [{ name: copy.name, state: copy.state }] : []),
  };
}

function parseJob(value: unknown, index: number): QueueJob | null {
  if (!isTable(value) || typeof value.job_id !== "string"
      || typeof value.state !== "string" || typeof value.harness !== "string") {
    return null;
  }
  return {
    seq: intOrNull(value.seq) ?? index + 1,
    job_id: value.job_id,
    group: groupOf(value.group, value.state),
    state: value.state,
    reason: text(value.reason),
    work: text(value.work) ?? "build",
    harness: value.harness,
    harnesses: Array.isArray(value.harnesses) ? texts(value.harnesses) : null,
    summary: text(value.summary),
    cwd: text(value.cwd) ?? "",
    entry: text(value.entry),
    position: intOrNull(value.position),
    moved_first: value.moved_first === true,
    model: text(value.model),
    run_harness: text(value.run_harness),
    since: text(value.since),
    ends_by: text(value.ends_by),
    bound_s: intOrNull(value.bound_s),
    bound_from: text(value.bound_from),
    request_id: text(value.request_id),
    session_id: text(value.session_id),
    ended_by_hand: value.ended_by_hand === true,
    created_at: text(value.created_at) ?? "",
    updated_at: text(value.updated_at) ?? "",
    ended_at: text(value.ended_at),
    notices: Array.isArray(value.notices)
      ? value.notices.map(parseNotice).filter((item): item is QueueNotice => item !== null)
      : [],
    count: text(value.count),
    watcher: value.watcher === true,
  };
}

/** The command count's eight numbers, or null when the value is missing or any of them is
 * no whole number. */
function parseCounts(value: unknown): QueueCounts | null {
  if (!isTable(value)) return null;
  const found = {
    in_count: intOrNull(value.in_count),
    commands_max: intOrNull(value.commands_max),
    counted_waiting: intOrNull(value.counted_waiting),
    out: intOrNull(value.out),
    run_waits_max: intOrNull(value.run_waits_max),
    wanting_in: intOrNull(value.wanting_in),
    watchers: intOrNull(value.watchers),
    watchers_max: intOrNull(value.watchers_max),
  };
  if (Object.values(found).some((number) => number === null)) return null;
  return found as QueueCounts;
}

/** The value of `/api/queue` or the `queue` topic, or null when malformed.
 * Preserves the exact entry and job order delivered by the server. */
export function parseQueueData(data: unknown): QueueJobs | null {
  if (!isTable(data)) return null;
  const { state, detail } = data;
  if (detail !== null && detail !== undefined && typeof detail !== "string") return null;
  if (state !== "up" && state !== "error") return null;
  if (state === "error") {
    return { state: "error", detail: detail ?? null, entries: [], presets_error: null,
             walked: 0, jobs: [], counts: null };
  }
  if (!Array.isArray(data.jobs)) return null;
  const entries = Array.isArray(data.entries)
    ? data.entries.map(parseEntry).filter((item): item is QueueEntry => item !== null)
    : [];
  const jobs = data.jobs.map(parseJob).filter((item): item is QueueJob => item !== null);
  return {
    state: "up",
    detail: null,
    entries,
    presets_error: text(data.presets_error),
    walked: intOrNull(data.walked) ?? 0,
    jobs,
    counts: parseCounts(data.counts),
  };
}

function parseRun(value: unknown): QueueRun | null {
  if (!isTable(value)) return null;
  return {
    n: intOrNull(value.n),
    request_id: text(value.request_id),
    session_id: text(value.session_id),
    entry: text(value.entry),
    harness: text(value.harness),
    model: text(value.model),
    target: text(value.target),
    bound_s: intOrNull(value.bound_s),
    bound_from: text(value.bound_from),
    ends_by: text(value.ends_by),
    bound_words: text(value.bound_words),
    outcome: text(value.outcome),
    end_reason: text(value.end_reason),
    exit_status: text(value.exit_status),
    ended_by_hand: value.ended_by_hand === true,
    run_log: text(value.run_log),
    handoff_path: text(value.handoff_path),
    handoff_first_line: text(value.handoff_first_line),
    handoff_note: text(value.handoff_note),
  };
}

function parseEvent(value: unknown): QueueEvent | null {
  if (!isTable(value) || typeof value.kind !== "string" || typeof value.at !== "string") return null;
  return {
    id: intOrNull(value.id) ?? 0,
    at: value.at,
    kind: value.kind,
    line: text(value.line) ?? "",
    detail: text(value.detail) ?? "{}",
  };
}

/** The value of `/api/queue-job`, or null when malformed. */
export function parseQueueDetail(data: unknown): QueueDetailAnswer | null {
  if (!isTable(data)) return null;
  const { state, detail } = data;
  if (detail !== null && detail !== undefined && typeof detail !== "string") return null;
  if (state !== "up" && state !== "error") return null;
  if (state === "error") {
    return { state: "error", detail: detail ?? null, item: null, refused: null };
  }
  const refused = parseRefusal(data.refused);
  const raw = data.item;
  if (!isTable(raw) || typeof raw.job_id !== "string" || typeof raw.state !== "string") {
    return { state: "up", detail: null, item: null, refused };
  }
  const settings: QueueSetting[] = Array.isArray(raw.settings)
    ? raw.settings
        .filter((row): row is Fields => isTable(row) && typeof row.name === "string" && typeof row.value === "string")
        .map((row) => ({ name: row.name as string, value: row.value as string }))
    : [];
  const runs = Array.isArray(raw.runs)
    ? raw.runs.map(parseRun).filter((item): item is QueueRun => item !== null)
    : [];
  const events = Array.isArray(raw.events)
    ? raw.events.map(parseEvent).filter((item): item is QueueEvent => item !== null)
    : [];
  return {
    state: "up",
    detail: null,
    refused,
    item: {
      seq: intOrNull(raw.seq) ?? 0,
      job_id: raw.job_id,
      state: raw.state,
      reason: text(raw.reason),
      work: text(raw.work) ?? "build",
      harness: text(raw.harness) ?? "any",
      harnesses: Array.isArray(raw.harnesses) ? texts(raw.harnesses) : null,
      chain: text(raw.chain) ?? raw.job_id,
      notify: text(raw.notify),
      cwd: text(raw.cwd) ?? "",
      actor: text(raw.actor) ?? "",
      entry: text(raw.entry),
      created_at: text(raw.created_at) ?? "",
      updated_at: text(raw.updated_at) ?? "",
      ended_at: text(raw.ended_at),
      position: intOrNull(raw.position),
      walked: intOrNull(raw.walked) ?? 0,
      moved_first: raw.moved_first === true,
      first_rank: intOrNull(raw.first_rank),
      wall_clock_note: text(raw.wall_clock_note) ?? "",
      argv: Array.isArray(raw.argv) ? texts(raw.argv) : null,
      settings,
      brief: text(raw.brief),
      runs,
      events,
    },
  };
}

/** Splits jobs into running, waiting and ended without ever re-sorting any group. */
export function groupJobs(jobs: readonly QueueJob[]): {
  running: QueueJob[];
  waiting: QueueJob[];
  ended: QueueJob[];
} {
  const running: QueueJob[] = [];
  const waiting: QueueJob[] = [];
  const ended: QueueJob[] = [];
  for (const job of jobs) {
    if (job.group === "running") running.push(job);
    else if (job.group === "ended") ended.push(job);
    else waiting.push(job);
  }
  return { running, waiting, ended };
}

/** One entry's wall-clock bound formatted cleanly without changing its seconds value. */
export function wallClockText(seconds: number): string {
  if (seconds >= 3600 && seconds % 3600 === 0) return `${seconds / 3600}h (${seconds} s)`;
  if (seconds >= 60 && seconds % 60 === 0) return `${seconds / 60}m (${seconds} s)`;
  return `${seconds} s`;
}

/** One running job's wall-clock bound, source and ends-by time, from `queue list`'s data,
 * the time in the shown zone and clock. */
export function runBoundText(
  job: Pick<QueueJob, "ends_by" | "bound_s" | "bound_from">,
  times: Times,
): string {
  const endsBy = shortStamp(job.ends_by, times);
  const bound = job.bound_s !== null
    ? `${wallClockText(job.bound_s)}${job.bound_from ? ` from ${job.bound_from}` : ""}`
    : null;
  if (endsBy && bound) return `ends by ${endsBy} (${bound})`;
  if (endsBy) return `ends by ${endsBy}`;
  if (bound) return `wall clock ${bound}`;
  return "";
}

/** One rotation entry's usage answer line, showing only what usage gave (`unread` when
 * none), `room expected` from `room_at`, and the early-clear note for harnesses usage
 * cannot pull. */
export function entryRoomText(entry: QueueEntry): string {
  const answer = entry.answer;
  if (answer === null) return "unread";
  let line = answer.has_room
    ? (answer.why && answer.why !== "room" ? `room · ${answer.why}` : "room")
    : `no room: ${answer.why || answer.reason}`;
  const expected = answer.room_expected ?? answer.room_at;
  if (expected) {
    line += `, room expected ${expected}`;
    if (!entry.pulled) {
      line += " (early clear shows after a run by hand)";
    }
  }
  return line;
}

/** The harness or command label shown on a job row. */
export function jobKindText(job: Pick<QueueJob, "harness" | "harnesses" | "summary">): string {
  if (job.harness === "command") {
    return `command${job.summary ? ` · ${job.summary}` : ""}`;
  }
  if (job.harnesses && job.harnesses.length > 0) {
    return job.harnesses.join(", ");
  }
  return job.harness || "any";
}

/** The Running section's count of running jobs, as `queue list`'s header counts them: the
 * jobs in the command count, the runs waiting outside it and the watchers counted apart,
 * each of its cap. A part whose cap is 0 and which counts nothing is left out; the first
 * always shows. Empty with no counts. */
export function countsText(counts: QueueCounts | null): string {
  if (counts === null) return "";
  const parts = [`${counts.in_count} of ${counts.commands_max} in the count`];
  if (counts.run_waits_max > 0 || counts.out > 0) {
    parts.push(`${counts.out} of ${counts.run_waits_max} waiting runs`);
  }
  if (counts.watchers_max > 0 || counts.watchers > 0) {
    parts.push(`${counts.watchers} of ${counts.watchers_max} watchers`);
  }
  return parts.join(" · ");
}

/** One waiting job's position line, directly from `queue list`'s data. */
export function positionText(job: Pick<QueueJob, "position">, walked: number): string {
  if (job.position === null) return "no position";
  return walked > 0 ? `position ${job.position} of ${walked}` : `position ${job.position}`;
}

/** A stored time (`since`, `ends_by`, `ended_at`, `created_at`) as a moment to the minute in
 * the shown zone and clock; none is empty, and text that is no time comes back as given. */
export function shortStamp(iso: string | null, times: Times): string {
  if (!iso) return "";
  return times.moment(iso.trim());
}

/** Where a running job's session link goes: sessions' transcript when sessions is
 * installed and the session id is known, else Home's launch row for its request id. */
export function sessionLink(
  run: { request_id: string | null; session_id: string | null; harness: string | null },
  sessionsInstalled: boolean,
): QueuePlace | null {
  if (sessionsInstalled && run.session_id && run.harness && run.harness !== "command") {
    return {
      module: "sessions",
      route: [run.harness, run.session_id].map(encodeURIComponent).join("/"),
      label: "Open session",
    };
  }
  if (run.request_id) {
    return {
      module: "ui",
      route: `#launch-${encodeURIComponent(run.request_id)}`,
      label: "Open launch",
    };
  }
  return null;
}

export function placeHref(place: QueuePlace): string {
  return place.route.startsWith("#")
    ? `/m/${place.module}/${place.route}`
    : `/m/${place.module}/${place.route}`;
}

/** Parses `/api/queue-hold`, `/api/queue-release` or `/api/queue-remove`. */
export function parseQueueAct(data: unknown): QueueActAnswer | null {
  if (!isTable(data)) return null;
  return {
    refused: parseRefusal(data.refused),
    lines: texts(data.lines),
  };
}

/** Parses `/api/queue-tick`. */
export function parseQueueTick(data: unknown): QueueTickAnswer | null {
  if (!isTable(data) || typeof data.outcome !== "string") return null;
  return {
    refused: parseRefusal(data.refused),
    outcome: data.outcome,
    enabled: typeof data.enabled === "boolean" ? data.enabled : null,
    lines: texts(data.lines),
  };
}

/** One of the Queue row's numbers in Home's shape: a count of jobs. */
export interface QueueFigure {
  label: "running" | "waiting" | "held";
  value: number;
}

/** The Queue row's line on Home, as the `detail` of a `moxi-home-row` event. */
export interface QueueRowReport {
  parts: Array<{ text: string }>;
  needs: 0;
  figures: QueueFigure[];
}

/** How many jobs run, wait and are held by hand. A held job waits in its group, so it is
 * counted as held and not as waiting. */
export function queueCounts(jobs: readonly QueueJob[]): Record<QueueFigure["label"], number> {
  const counts = { running: 0, waiting: 0, held: 0 };
  for (const job of jobs) {
    if (job.group === "running") counts.running += 1;
    else if (job.group === "waiting") counts[job.state === "held" ? "held" : "waiting"] += 1;
  }
  return counts;
}

/** The Queue row's line for Home: what runs, waits and is held, the counts that are not
 * none, with all three as figures, and no need. Null when the queue holds no such job, or
 * has not been read, or could not be. */
export function queueReport(value: QueueJobs | null): QueueRowReport | null {
  if (value === null || value.state !== "up") return null;
  const counts = queueCounts(value.jobs);
  const figures: QueueFigure[] = (["running", "waiting", "held"] as const)
    .map((label) => ({ label, value: counts[label] }));
  const said = figures.filter((figure) => figure.value > 0);
  if (said.length === 0) return null;
  return { parts: [{ text: said.map((figure) => `${figure.value} ${figure.label}`).join(" · ") }], needs: 0, figures };
}
