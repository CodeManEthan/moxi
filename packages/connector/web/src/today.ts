// Today's model, with no DOM so the Node tests can drive it: `/api/calls`' answer, the
// group's closed line, and one row per call with what it did and how it ended.
//
// What a send did is worded from `sent` alone: `nothing was sent` only for `no`, and
// `maybe` is a send that may have gone out whatever its `ending` says. Whether a call
// failed is `failed`, the one function the closed line and the rows share.

import type { Times } from "/m/ui/client.js";

import { signinName } from "./words.ts";

/** The fields of a call that the page words, as `/api/calls` gives them. */
export interface CallFields {
  recipients?: string[];
  returned?: number;
  more_waiting?: number;
  cleared?: number;
  waited?: number;
  replied?: boolean;
  other_unread?: number;
  identity?: string;
  facilitate?: string;
}

/** One granted tool call. `grant` is a key the page keeps and never draws; the grant's
 * `label`, `app`, `client_name`, `kind` and `made` are null for one the file no longer
 * holds. */
export interface Call {
  at: number;
  grant: string | null;
  label: string | null;
  app: string | null;
  client_name: string | null;
  kind: string | null;
  made: number | null;
  tool: string | null;
  title: string | null;
  provider: string | null;
  ending: string | null;
  sent: string | null;
  refusal: string | null;
  fields: CallFields;
}

/** `/api/calls`' answer for one day. */
export interface Calls {
  state: "up" | "error";
  detail: string | null;
  today: string | null;
  day: string | null;
  calls: Call[];
  earlier: string[];
}

function text(value: unknown): string | null {
  return typeof value === "string" && value !== "" ? value : null;
}

function number(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function fields(value: unknown): CallFields {
  if (typeof value !== "object" || value === null || Array.isArray(value)) return {};
  const row = value as Record<string, unknown>;
  const out: CallFields = {};
  if (Array.isArray(row.recipients)) {
    out.recipients = row.recipients.filter((one): one is string => typeof one === "string" && one !== "");
  }
  for (const key of ["returned", "more_waiting", "cleared", "other_unread"] as const) {
    const n = number(row[key]);
    if (n !== null) out[key] = n;
  }
  const waited = number(row.waited);
  if (waited !== null) out.waited = waited;
  if (typeof row.replied === "boolean") out.replied = row.replied;
  const identity = text(row.identity);
  if (identity !== null) out.identity = identity;
  const facilitate = text(row.facilitate);
  if (facilitate !== null) out.facilitate = facilitate;
  return out;
}

function call(value: unknown): Call | null {
  if (typeof value !== "object" || value === null) return null;
  const row = value as Record<string, unknown>;
  const at = number(row.at);
  if (at === null) return null;
  return {
    at,
    grant: text(row.grant),
    label: text(row.label),
    app: text(row.app),
    client_name: text(row.client_name),
    kind: text(row.kind),
    made: number(row.made),
    tool: text(row.tool),
    title: text(row.title),
    provider: text(row.provider),
    ending: text(row.ending),
    sent: text(row.sent),
    refusal: text(row.refusal),
    fields: fields(row.fields),
  };
}

/** A list of kept days, each the server's `YYYY-MM-DD` string. */
export function days(value: unknown): string[] {
  return Array.isArray(value)
    ? value.filter((one): one is string => typeof one === "string" && /^\d{4}-\d{2}-\d{2}$/.test(one)) : [];
}

/** The answer from `/api/calls`' data; null when the data is no answer at all. */
export function parseCalls(data: unknown): Calls | null {
  if (typeof data !== "object" || data === null || Array.isArray(data)) return null;
  const d = data as Record<string, unknown>;
  if (d.state !== "up" && d.state !== "error") return null;
  return {
    state: d.state,
    detail: text(d.detail),
    today: text(d.today),
    day: text(d.day),
    calls: Array.isArray(d.calls) ? d.calls.map(call).filter((one): one is Call => one !== null) : [],
    earlier: days(d.earlier),
  };
}

// -- failed -------------------------------------------------------------------------------

/** A call failed when it didn't end `ok`, or it is a send that may have gone out. */
export function failed(row: Call): boolean {
  return row.ending !== "ok" || row.sent === "maybe";
}

// -- names --------------------------------------------------------------------------------

export const SINCE_REMOVED = "a sign-in since removed";

/** The sign-in a call names: by section 1's rule, or `a sign-in since removed` for a grant
 * the file no longer holds. */
export function callerName(row: Call, times: Times): string {
  if (row.kind === null && row.label === null && row.app === null && row.client_name === null) return SINCE_REMOVED;
  return signinName(row, times);
}

// -- the closed line ----------------------------------------------------------------------

export const NO_CALL_TODAY = "no call today";

function calls(n: number): string {
  return n === 1 ? "1 call" : `${n} calls`;
}

/** The closed line: `<n> calls, all from <name>` or `<n> calls: <name> <k>, …`, the most
 * first, and after it `<f> failed, last at <time>` when any did. Calls are counted by
 * grant, so two sign-ins with one name stay apart. */
export function closedLine(list: Calls, times: Times): string {
  if (list.calls.length === 0) return NO_CALL_TODAY;
  const by = new Map<string, { name: string; n: number }>();
  for (const row of list.calls) {
    const key = row.grant ?? "";
    const one = by.get(key);
    if (one) one.n += 1;
    else by.set(key, { name: callerName(row, times), n: 1 });
  }
  const groups = [...by.values()].sort((a, b) => b.n - a.n);
  const n = list.calls.length;
  let line = groups.length === 1
    ? `${calls(n)}, ${n === 1 ? "from" : "all from"} ${groups[0].name}`
    : `${calls(n)}: ${groups.map((one) => `${one.name} ${one.n}`).join(", ")}`;
  const bad = list.calls.filter(failed);
  if (bad.length > 0) {
    const last = Math.max(...bad.map((row) => row.at));
    line += ` · ${bad.length} failed, last at ${times.near(last, { words: true })}`;
  }
  return line;
}

// -- a call's words -----------------------------------------------------------------------

export const LISTED_AGENTS = "listed your agents";
export const SEND_REFUSED = "a send was refused; nothing was sent";
export const SEND_MAYBE = "a send that may have gone out";
export const FAILED_IN_CONNECTOR = "failed in the connector";
export const CUT_BY_RESTART = "cut by a restart";
export const HUNG_UP = "the app hung up before the answer";

/** A plain word for each refusal code the connector and comms give; a code not here is
 * shown as itself. */
export const REFUSALS: Readonly<Record<string, string>> = Object.freeze({
  "bad-input": "bad input",
  busy: "busy",
  "display-unsafe": "text that can't be shown safely",
  "facilitate-unsaved": "not saved",
  "identifier-required": "no identifier given",
  "identity-refused": "identity refused",
  "identity-unsupported": "not for this sign-in's identity",
  "instructions-unavailable": "instructions unavailable",
  "invalid-arguments": "arguments that don't fit",
  "limit-shape": "arguments that don't fit",
  "name-held": "the name is held",
  offline: "offline",
  "order-shape": "arguments that don't fit",
  reconnecting: "reconnecting",
  "skip-shape": "arguments that don't fit",
  timeout: "timed out",
  "unknown-tool": "no such tool",
  "wait-shape": "arguments that don't fit",
});

const SENDS = new Set(["send", "send_and_wait"]);

function isComms(row: Call, tool: string): boolean {
  return row.provider === "comms" && row.tool === tool;
}

/** Whether a call is one of comms' sends. */
export function isSend(row: Call): boolean {
  return row.provider === "comms" && row.tool !== null && SENDS.has(row.tool);
}

function messages(n: number): string {
  if (n === 0) return "read no new messages";
  return n === 1 ? "read 1 new message" : `read ${n} new messages`;
}

function seconds(s: number): string {
  return `${Math.round(s)} s`;
}

function checkMessages(f: CallFields): string {
  const parts: string[] = [];
  if (f.returned !== undefined) parts.push(messages(f.returned));
  else if (f.cleared === undefined) parts.push("read new messages");
  if (f.more_waiting !== undefined && parts.length > 0) {
    parts[0] += f.more_waiting > 0 ? `, ${f.more_waiting} more waiting` : ", none waiting";
  }
  if (f.cleared !== undefined && f.cleared > 0) parts.push(`cleared ${f.cleared}`);
  return parts.length ? parts.join(", ") : "read new messages";
}

function sentWords(row: Call): string {
  const f = row.fields;
  const to = f.recipients && f.recipients.length > 0 ? `sent to ${f.recipients.join(", ")}` : "sent";
  if (f.waited === undefined || f.replied === undefined) return to;
  return `${to} and waited: ${f.replied ? "replied in" : "no reply in"} ${seconds(f.waited)}`;
}

/** What a call did. A send is worded from `sent` alone; the other tools of comms and the
 * facilitate switch by what they did, once they did it; any other by its title, or its
 * name without one. */
export function didWords(row: Call): string {
  if (isSend(row)) {
    if (row.sent === "yes") return sentWords(row);
    if (row.sent === "no") return SEND_REFUSED;
    return SEND_MAYBE;
  }
  if (row.provider === "connector" && row.tool === "facilitate"
      && (row.fields.facilitate === "on" || row.fields.facilitate === "off")) {
    return `turned facilitate mode ${row.fields.facilitate}`;
  }
  if (row.ending === "ok") {
    if (isComms(row, "agents")) return LISTED_AGENTS;
    if (isComms(row, "check_messages")) return checkMessages(row.fields);
  }
  const name = row.title ?? row.tool;
  return name === null ? "used a tool" : `used ${name}`;
}

/** How a call ended, after its words; null for `ok`. */
export function endingWords(row: Call): string | null {
  switch (row.ending) {
    case "ok":
      return null;
    case "failed":
      return FAILED_IN_CONNECTOR;
    case "cut":
      return CUT_BY_RESTART;
    case "hung-up":
      return HUNG_UP;
    case "refused": {
      if (row.refusal === null) return "refused";
      const why = Object.hasOwn(REFUSALS, row.refusal) ? REFUSALS[row.refusal] : row.refusal;
      return `refused · ${why}`;
    }
    default:
      return row.ending;
  }
}

/** One call as Today's opened list draws it: its time, the sign-in it names, what it did,
 * how it ended, `as <identity>` when comms logged one, and its status mark (red for a call
 * that failed, amber for a send that may have gone out). */
export interface CallRow {
  at: number;
  time: string;
  name: string;
  did: string;
  ended: string | null;
  as: string | null;
  mark: "failed" | "waiting" | "idle";
}

export function callRows(list: Calls, times: Times): CallRow[] {
  return list.calls.map((row) => ({
    at: row.at,
    time: times.clock(row.at),
    name: callerName(row, times),
    did: didWords(row),
    ended: endingWords(row),
    as: row.fields.identity === undefined ? null : `as ${row.fields.identity}`,
    mark: row.sent === "maybe" ? "waiting" : failed(row) ? "failed" : "idle",
  }));
}

export const TODAY_FOOT = "A call names its sign-in. Nothing in it says which device it came from, and the log "
  + "never holds message text.";
export const EARLIER_DAYS = "Earlier days";

/** An earlier day as its link reads: `yesterday`, a weekday within the week, else its date. */
export function dayWords(day: string, times: Times): string {
  return times.date(day, { words: true });
}

/** The closed line's status mark: red when a call failed, amber when the only trouble is a
 * send that may have gone out, plain otherwise. */
export function dayMark(list: Calls): "failed" | "waiting" | "idle" {
  if (list.calls.some((row) => failed(row) && row.sent !== "maybe")) return "failed";
  return list.calls.some((row) => row.sent === "maybe") ? "waiting" : "idle";
}
