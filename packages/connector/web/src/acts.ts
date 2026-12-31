// The page's acts, with no DOM so the Node tests can drive them: a press and its job, the
// status read each second while it runs, and the words of Shut off's confirm and report.
//
// A press makes a new job id, 32 lower-case hex characters, and sends its act once; a
// second press while one runs sends nothing. `/api/status?job=` is read each second while
// the job runs. Its `steps` list only the steps that have started, so a step not listed is
// waiting, not failed. An `unknown` phase, a 502 or 504 to the press, no answer to it, or
// 30 s of status reads that fail end the press as one that may have been done, and the
// page reads everything again. A 422 is a refusal: its sentence, and under it the verb that
// does the same at the terminal.

import type { ApiResult, Times } from "/m/ui/client.js";

import type { Signin, Signins } from "./signins.ts";
import { signinName, turnOnSteps } from "./words.ts";
import type { Door, Step } from "./words.ts";

// -- a press and its job --------------------------------------------------------------------

/** The page's three acts, by their route's name. */
export type Act = "shut-off" | "revoke" | "check";

/** A fresh job id for one press: 32 lower-case hex characters from `bytes` (16 random
 * bytes). */
export function jobId(bytes: Uint8Array): string {
  return [...bytes].map((b) => b.toString(16).padStart(2, "0")).join("").slice(0, 32);
}

/** One step of a job, as the status answer gives it. */
export interface ActStep {
  step: string;
  state: string;
  code: string | null;
}

/** The status answer of a job, its common keys aside. */
export interface Status {
  phase: "running" | "done" | "failed" | "refused" | "unknown";
  act: string | null;
  outcome: string | null;
  code: string | null;
  refusal: string | null;
  passed: boolean | null;
  failed: string | null;
  unsigned_status: number | null;
  steps: ActStep[];
}

const PHASES = new Set(["running", "done", "failed", "refused", "unknown"]);

function text(value: unknown): string | null {
  return typeof value === "string" && value !== "" ? value : null;
}

/** The status from `/api/status`' data; null when it is no status answer. */
export function parseStatus(data: unknown): Status | null {
  if (typeof data !== "object" || data === null || Array.isArray(data)) return null;
  const d = data as Record<string, unknown>;
  if (typeof d.phase !== "string" || !PHASES.has(d.phase)) return null;
  const steps: ActStep[] = [];
  for (const one of Array.isArray(d.steps) ? d.steps : []) {
    if (typeof one !== "object" || one === null) continue;
    const row = one as Record<string, unknown>;
    const step = text(row.step);
    const state = text(row.state);
    if (step !== null && state !== null) steps.push({ step, state, code: text(row.code) });
  }
  const status = d.unsigned_status;
  return {
    phase: d.phase as Status["phase"],
    act: text(d.act),
    outcome: text(d.outcome),
    code: text(d.code),
    refusal: text(d.refusal),
    passed: typeof d.passed === "boolean" ? d.passed : null,
    failed: text(d.failed),
    unsigned_status: typeof status === "number" && Number.isInteger(status) ? status : null,
    steps,
  };
}

/** How a press stands: `sending` until the act answers; `running` while its job runs;
 * `ended` once the job has; `maybe` when the page can't tell whether it was done; `refused`
 * when the act was refused before it ran (a 422, or another answer that isn't a 202). */
export type PressState = "sending" | "running" | "ended" | "maybe" | "refused";

/** One press of an act. `seen` holds when each step was first seen ended, and `since` when
 * each was first seen running, in seconds. */
export interface Press {
  act: Act;
  job: string;
  grant: string | null;
  state: PressState;
  status: Status | null;
  /** A refusal's sentence: a 422's, or the words of another answer that isn't a 202. */
  refusal: string | null;
  seen: Record<string, number>;
  since: Record<string, number>;
}

/** How often the status is read while a job runs. */
export const STATUS_EVERY_MS = 1000;
/** How long status reads may fail before the page can't tell whether it was done. */
export const STATUS_FAILS_FOR_S = 30;

/** What the runner needs from the page: the requests, the time and a timer. */
export interface RunnerSeams {
  send: (path: string, body?: object) => Promise<ApiResult>;
  random: () => Uint8Array;
  now: () => number;
  later: (fn: () => void, ms: number) => unknown;
  cancel: (timer: unknown) => void;
  /** Something about a press changed: draw it. */
  changed: () => void;
  /** A press ended, or may have been done: read everything again. */
  settled: (press: Press) => void;
}

function unsentWords(status: number): string {
  return `The connector's page server answered with status ${status}, so nothing was done.`;
}

/** The acts the page presses, one job at a time for each act. */
export class Runner {
  /** The press of each act the page shows, the last one, until it is cleared. */
  presses = new Map<Act, Press>();
  #seams: RunnerSeams;
  #timers = new Map<Act, unknown>();
  #failingSince = new Map<Act, number>();
  #closed = false;

  constructor(seams: RunnerSeams) {
    this.#seams = seams;
  }

  /** Whether a press of `act` is sent or its job runs. */
  busy(act: Act): boolean {
    const press = this.presses.get(act);
    return press !== undefined && (press.state === "sending" || press.state === "running");
  }

  /** Presses `act` with `body`: a new job id, sent once. Nothing is sent while a press of
   * the same act is under way. Gives the press, or null when none was sent. A press that is
   * sent ends what the other acts ended in: what a press ended in stays readable until it is
   * closed or something else is pressed. Another act's press that still runs stays. */
  press(act: Act, body: Record<string, unknown> = {}): Press | null {
    if (this.#closed || this.busy(act)) return null;
    const job = jobId(this.#seams.random());
    const grant = typeof body.grant === "string" ? body.grant : null;
    const press: Press = { act, job, grant, state: "sending", status: null, refusal: null, seen: {}, since: {} };
    for (const other of [...this.presses.keys()]) {
      if (other !== act && !this.busy(other)) this.presses.delete(other);
    }
    this.presses.set(act, press);
    this.#seams.changed();
    void this.#send(press, { ...body, job });
    return press;
  }

  /** Forgets the last press of `act` once it is over, so the page draws it no longer. */
  clear(act: Act): void {
    if (!this.busy(act)) this.presses.delete(act);
  }

  close(): void {
    this.#closed = true;
    for (const timer of this.#timers.values()) this.#seams.cancel(timer);
    this.#timers.clear();
  }

  async #send(press: Press, body: object): Promise<void> {
    let answer: ApiResult;
    try {
      answer = await this.#seams.send(`api/${press.act}`, body);
    } catch {
      answer = { status: 0, data: null };
    }
    if (this.#closed || this.presses.get(press.act) !== press) return;
    if (answer.status === 202) {
      press.state = "running";
      this.#seams.changed();
      this.#schedule(press);
      return;
    }
    if (answer.status === 0 || answer.status === 502 || answer.status === 504) {
      this.#end(press, "maybe");
      return;
    }
    press.state = "refused";
    const said = answer.data !== null && typeof answer.data === "object" ? text(answer.data.refused) : null;
    press.refusal = answer.status === 422 && said !== null ? said : unsentWords(answer.status);
    this.#seams.changed();
  }

  #schedule(press: Press): void {
    this.#timers.set(press.act, this.#seams.later(() => void this.#poll(press), STATUS_EVERY_MS));
  }

  async #poll(press: Press): Promise<void> {
    this.#timers.delete(press.act);
    let answer: ApiResult;
    try {
      answer = await this.#seams.send(`api/status?job=${press.job}`);
    } catch {
      answer = { status: 0, data: null };
    }
    if (this.#closed || this.presses.get(press.act) !== press) return;
    const now = this.#seams.now();
    const status = answer.status === 200 ? parseStatus(answer.data) : null;
    if (status === null) {
      const since = this.#failingSince.get(press.act) ?? now;
      this.#failingSince.set(press.act, since);
      if (now - since >= STATUS_FAILS_FOR_S) {
        this.#end(press, "maybe");
        return;
      }
      this.#schedule(press);
      return;
    }
    this.#failingSince.delete(press.act);
    press.status = status;
    for (const step of status.steps) {
      if (step.state === "running") press.since[step.step] ??= now;
      else press.seen[step.step] ??= now;
    }
    if (status.phase === "unknown") {
      this.#end(press, "maybe");
      return;
    }
    if (status.phase === "running") {
      this.#seams.changed();
      this.#schedule(press);
      return;
    }
    this.#end(press, "ended");
  }

  #end(press: Press, state: "ended" | "maybe"): void {
    press.state = state;
    this.#failingSince.delete(press.act);
    this.#seams.changed();
    this.#seams.settled(press);
  }
}

/** The words of a press that may have been done. */
export const MAYBE_DONE = "It may have been done.";
/** The verb at the terminal that does what each act does, shown under a refusal. */
export const TERMINAL_VERB: Readonly<Record<Act, string>> = Object.freeze({
  "shut-off": "moxi connector disable",
  revoke: "moxi connector grants",
  check: "moxi connector check",
});

// -- Shut off's confirm ---------------------------------------------------------------------

export const SHUT_OFF = "Shut off";
export const SHUT_IT_OFF = "Shut it off";
export const LEAVE_IT_ON = "Leave it on";
export const REVOKES_EVERY = "Revokes every sign-in";
export const TURNS_OFF = "Turns off the switch and stops the connector's server";
export const REMOVES_ADDRESS = "Removes the public address";
export const RECORD_UNREADABLE = "Tunnel's record can't be read, so a public address may stay";
export const TYPED_ADDRESS = "The address you typed is yours to take down";
export const TO_REOPEN = "To reopen it, at your terminal:";
export const SIGN_IN_AGAIN = "Each app signs in again with a new code; an app with a key needs a new key.";
export const AGENTS_UNTOUCHED = "Agents and their mail are not touched.";
export const APPS_KEEP_IT = "The apps keep the connector in their lists; its calls fail until you reopen it.";

/** Names joined as a sentence lists them: `A`, `A and B`, `A, B and C`. */
export function joined(names: readonly string[]): string {
  if (names.length <= 1) return names.join("");
  return `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
}

/** Whether the Door's row offers `Shut off`: unless the door is off with nobody answering
 * and nothing left of a public address. */
export function shutOffered(door: Door | null): boolean {
  if (door === null || door.state !== "up" || door.elsewhere !== null || door.switch === null) return false;
  if (door.switch || door.server !== "nobody") return true;
  return door.faults.some((one) => one.kind === "forwards" || one.kind === "tunnel-record");
}

/** Shut off's confirm: one line per step that will run, from the Door and sign-in reads;
 * then how to reopen. */
export interface ShutConfirm {
  lines: string[];
  reopen: Step[];
  after: string[];
}

/** `signins` is null when the sign-ins can't be read here; then every sign-in is named. */
export function shutConfirm(door: Door, signins: Signins | null, times: Times,
                            { tunnel, comms }: { tunnel: boolean; comms: boolean }): ShutConfirm {
  const lines: string[] = [];
  if (signins === null || door.faults.some((one) => one.kind === "grants")) lines.push(REVOKES_EVERY);
  else if (signins.live.length > 0) lines.push(`Revokes ${joined(signins.live.map((row) => signinName(row, times)))}`);
  lines.push(TURNS_OFF);
  if (tunnel && door.tunnel === "entry") lines.push(REMOVES_ADDRESS);
  if (tunnel && door.tunnel === "unreadable") lines.push(RECORD_UNREADABLE);
  if (door.source === "public_url" && door.address !== null) lines.push(TYPED_ADDRESS);
  return { lines, reopen: turnOnSteps(tunnel), after: [SIGN_IN_AGAIN, ...(comms ? [AGENTS_UNTOUCHED] : []),
                                                        APPS_KEEP_IT] };
}

// -- Shut off's report ----------------------------------------------------------------------

/** One fix: a command to copy, with dim words after it, or words alone. */
export interface Fix {
  command: string | null;
  note: string | null;
}

/** One line of the report: its step, how it stands, its words, when it ended, and for a
 * failure the fixes that work in that state. */
export interface ReportLine {
  step: string;
  state: "running" | "done" | "failed";
  text: string;
  at: number | null;
  fixes: Fix[];
  /** A dim line under a step still running. */
  note: string | null;
}

export const RUNNING_WORDS: Readonly<Record<string, string>> = Object.freeze({
  revoke: "Revoking every sign-in…",
  switch: "Turning off the switch and stopping the connector's server…",
  address: "Taking down the public address…",
});
export const DONE_WORDS: Readonly<Record<string, string>> = Object.freeze({
  revoke: "Every sign-in is revoked",
  switch: "The connector's server has stopped",
  address: "Tunnel took the public address down",
});
export const ADDRESS_GONE = "Tunnel no longer held an address";
export const ADDRESS_NONE = "Tunnel held no address";
/** How long a switch step runs before the page says why it may be held up. */
export const SWITCH_SLOW_S = 30;
export const SWITCH_HELD = "Another Moxi command, such as an install, may be holding this up. It goes on when that ends.";

const DISABLE = "moxi connector disable";
const TUNNEL_DOCTOR = "moxi doctor tunnel";
const TUNNEL_REPAIR = "moxi tunnel repair";
const TUNNEL_REMOVE = "moxi tunnel remove connector/mcp";
const fix = (command: string | null, note: string | null = null): Fix => ({ command, note });

export const GRANTS_UNREADABLE = "The grants file can't be read, so no sign-in was revoked. Move grants.json out of "
  + "the connector's grants folder. With no file there is no sign-in.";
export const NAMES_THE_FOLDER = "names the folder";

/** The words and fixes of a failed revoke, for Shut off's step and for Revoke. */
export function revokeFailure(code: string | null, { one }: { one: boolean }): { text: string; fixes: Fix[] } {
  if (code === "unreadable") return { text: GRANTS_UNREADABLE, fixes: [fix("moxi paths connector", NAMES_THE_FOLDER)] };
  if (one) {
    return { text: "The sign-in wasn't revoked.",
             fixes: [fix("moxi connector grants", "lists the ids moxi connector revoke takes")] };
  }
  return { text: "The sign-ins weren't revoked.",
           fixes: [fix(DISABLE, "revokes them the same way, and keeps the apps' registrations")] };
}

const SWITCH_FAILURES: Readonly<Record<string, { text: string; fixes: Fix[] }>> = Object.freeze({
  locked: { text: "The switch wasn't turned off: another Moxi command held the settings.", fixes: [fix(DISABLE)] },
  config: { text: "The switch wasn't turned off: the connector's settings can't be changed as they stand.",
            fixes: [fix("moxi config connector check", "names what to correct"), fix(DISABLE, "then")] },
  units: { text: "The switch is off, but the connector's service didn't follow.",
           fixes: [fix("moxi install connector")] },
  "still-on": { text: "The switch and the service are off, but a server still answers as the connector.", fixes: [] },
  unknown: { text: "The switch and the service are off, but Moxi can't tell whether the server has stopped. This "
               + "page looks again every 30 s.", fixes: [] },
  raised: { text: "The switch wasn't turned off.", fixes: [fix(DISABLE)] },
});

/** The address step's failures: section 5's table, with the commands that work then. */
export const ADDRESS_FAILURES: Readonly<Record<string, { text: string; fixes: Fix[] }>> = Object.freeze({
  record: { text: "Tunnel's record can't be read, so the address may still be up.", fixes: [fix(TUNNEL_DOCTOR)] },
  unit: { text: "Tunnel dropped the address, but cloudflared may still serve it.", fixes: [fix(TUNNEL_REPAIR)] },
  locked: { text: "Another change to tunnel's addresses is under way. This one changed nothing.",
            fixes: [fix(TUNNEL_REMOVE)] },
  busy: { text: "Another change to tunnel's addresses is under way. This one changed nothing.",
          fixes: [fix(TUNNEL_REMOVE)] },
  half: { text: "The removal didn't finish, so the address may still be up.", fixes: [fix(TUNNEL_REPAIR)] },
  unread: { text: "Tailscale couldn't be read, so the address was left as it is. Once Tailscale runs:",
            fixes: [fix(TUNNEL_REMOVE)] },
  kept: { text: "The removal failed, so the address may still be up.", fixes: [fix(TUNNEL_REMOVE)] },
  refused: { text: "Tunnel won't take the address down as things stand. The first command says why and what to do; "
               + "the second takes down what is left after that.", fixes: [fix(TUNNEL_DOCTOR), fix(TUNNEL_REMOVE)] },
  raised: { text: "The removal failed, so the address may still be up.", fixes: [fix(TUNNEL_DOCTOR)] },
});

function failureOf(step: ActStep): { text: string; fixes: Fix[] } {
  if (step.step === "revoke") return revokeFailure(step.code, { one: false });
  if (step.step === "switch") return SWITCH_FAILURES[step.code ?? "raised"] ?? SWITCH_FAILURES.raised;
  if (step.step === "address") return ADDRESS_FAILURES[step.code ?? "raised"] ?? ADDRESS_FAILURES.raised;
  return { text: `The ${step.step} step failed.`, fixes: [] };
}

/** Shut off's report: a line per step that has started, as the status lists them. The
 * address step's line for a tunnel that isn't installed, which holds nothing, is left out. */
export function reportLines(press: Press, now: number, { tunnel }: { tunnel: boolean }): ReportLine[] {
  const out: ReportLine[] = [];
  for (const step of press.status?.steps ?? []) {
    const at = press.seen[step.step] ?? null;
    if (step.state === "running") {
      const since = press.since[step.step];
      const slow = step.step === "switch" && since !== undefined && now - since >= SWITCH_SLOW_S;
      out.push({ step: step.step, state: "running", text: RUNNING_WORDS[step.step] ?? step.step, at: null, fixes: [],
                 note: slow ? SWITCH_HELD : null });
    } else if (step.state === "failed") {
      out.push({ step: step.step, state: "failed", at, note: null, ...failureOf(step) });
    } else if (step.step === "address" && step.state === "skipped") {
      if (tunnel) out.push({ step: step.step, state: "done", text: ADDRESS_NONE, at, fixes: [], note: null });
    } else {
      const text = step.step === "address" && step.code === "gone" ? ADDRESS_GONE
        : DONE_WORDS[step.step] ?? step.step;
      out.push({ step: step.step, state: "done", text, at, fixes: [], note: null });
    }
  }
  return out;
}

// -- Revoke ---------------------------------------------------------------------------------

export const REVOKE = "Revoke";
export const KEEP_IT = "Keep it";
export const STOPS_AT_NEXT_CALL = "It stops at its next call. The other sign-ins and the door stay.";
export const RETURN_SIGNIN = "To let it back in, make a new code at your terminal.";
export const RETURN_KEY = "To let it back in, make a new key at your terminal.";
export const ALREADY_REVOKED = "It was already revoked.";
export const NO_LONGER_KEPT = "That sign-in is no longer kept.";

/** Revoke's confirm, under its row: the question, then what it does and how to return. */
export function revokeConfirm(row: Signin, times: Times): { question: string; lines: string[] } {
  return { question: `Revoke ${signinName(row, times)}?`,
           lines: [STOPS_AT_NEXT_CALL, row.kind === "key" ? RETURN_KEY : RETURN_SIGNIN] };
}

/** What a press's outcome says under its row or line: its words, how it stands, and for a
 * failure the fixes that work then. */
export interface Outcome {
  state: "running" | "done" | "failed";
  text: string;
  fixes: Fix[];
}

/** Revoke's outcome: none once it revoked, as the row leaves. */
export function revokeOutcome(press: Press, name: string): Outcome | null {
  if (press.state === "sending" || press.state === "running") {
    return { state: "running", text: `Revoking ${name}…`, fixes: [] };
  }
  const status = press.status;
  if (press.state !== "ended" || status === null) return null;
  if (status.phase === "done") {
    if (status.outcome === "already") return { state: "done", text: ALREADY_REVOKED, fixes: [] };
    if (status.outcome === "unknown") return { state: "done", text: NO_LONGER_KEPT, fixes: [] };
    return null;
  }
  return { state: "failed", ...revokeFailure(status.code, { one: true }) };
}

/** Where a press's outcome is drawn: `here`, under the row or line it is about, while the
 * page draws that; else `apart`, in a place of its group that outlives the row or line, so
 * what the press ended in stays readable until it is closed. Null when there is nothing to
 * say: a revoke that took, whose row leaves. */
export function outcomePlace(press: Press, outcome: Outcome | null, drawn: boolean): "here" | "apart" | null {
  if (outcome === null && press.state !== "maybe" && press.state !== "refused") return null;
  return drawn ? "here" : "apart";
}

// -- Check again ----------------------------------------------------------------------------

export const CHECK_AGAIN = "Check again";
export const CHECKING = "Checking…";
export const CHECK_PASSED = "The check passed.";
export const CHECK_REFUSALS: Readonly<Record<string, string>> = Object.freeze({
  off: "The connector is off.",
  "no-answer": "The connector's server isn't running.",
  unknown: "The connector's server didn't answer in time.",
  "no-address": "The connector's server has no public address to check.",
});
export const STEP_FAILED: Readonly<Record<string, string>> = Object.freeze({
  register: "the connector's server didn't take the check",
  reach: "the address didn't reach this connector",
});

/** The words of the unsigned call's failure, from the status it got. */
export function unsignedWords(status: number | null): string {
  if (status === null) return "a call without a sign-in didn't connect";
  if (status >= 200 && status < 300) return "a call without a sign-in was answered, not refused";
  return `a call without a sign-in got status ${status}, not the refusal an app needs`;
}

/** Check again's outcome, on the Checked line. */
export function checkOutcome(press: Press): Outcome | null {
  if (press.state === "sending" || press.state === "running") return { state: "running", text: CHECKING, fixes: [] };
  const status = press.status;
  if (press.state !== "ended" || status === null) return null;
  if (status.phase === "refused") {
    return { state: "failed", text: CHECK_REFUSALS[status.refusal ?? ""] ?? CHECK_REFUSALS.unknown, fixes: [] };
  }
  if (status.phase === "done" && status.passed === true) return { state: "done", text: CHECK_PASSED, fixes: [] };
  const why = status.failed === "unsigned" ? unsignedWords(status.unsigned_status)
    : STEP_FAILED[status.failed ?? ""] ?? null;
  // The Door, read again after the check, gives the fault and its fix.
  return { state: "failed", text: why === null ? "The check failed." : `The check failed: ${why}.`, fixes: [] };
}
