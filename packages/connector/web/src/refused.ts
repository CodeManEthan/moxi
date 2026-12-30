// Refused's model, with no DOM so the Node tests can drive it: `/api/refused`' answer, the
// group's closed line, and its opened lines: a row per kind, the first with its busiest
// minute, wrong codes by client, an earlier day's burns, the calls from sign-ins that had
// ended, and the return addresses refused.
//
// A burn stands on an earlier day alone: today's is the Door's fault.

import type { Times } from "/m/ui/client.js";

import { days } from "./today.ts";
import { appName } from "./words.ts";

/** The kinds of what the door turned away, in the order they are drawn. */
export const KINDS = Object.freeze(["no-sign-in", "bad-sign-in", "turned-away", "slowed"] as const);
export type Kind = (typeof KINDS)[number];

/** Wrong sign-in codes typed by one client. */
export interface Codes {
  client_name: string | null;
  registered: number | null;
  signed_in: boolean;
  misses: number;
  first: number;
  last: number;
}

/** A burn that dropped codes: the label of each, null for a code without one. */
export interface Burn {
  at: number;
  dropped: (string | null)[];
}

/** A return address a registration was refused for. */
export interface Callback {
  client_name: string | null;
  app_address: string;
  at: number;
}

/** `/api/refused`' answer for one day. A part not read is null. */
export interface Refused {
  state: "up" | "error";
  detail: string | null;
  today: string | null;
  day: string | null;
  kinds: Partial<Record<Kind, number>> | null;
  ended_calls: number | null;
  busiest: { at: number; count: number } | null;
  codes: Codes[];
  burns: Burn[];
  callbacks: Callback[];
  earlier: string[];
}

function text(value: unknown): string | null {
  return typeof value === "string" && value !== "" ? value : null;
}

function number(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === "object" && value !== null && !Array.isArray(value) ? value as Record<string, unknown> : null;
}

function list<T>(value: unknown, one: (row: Record<string, unknown>) => T | null): T[] {
  if (!Array.isArray(value)) return [];
  return value.map(record).map((row) => (row === null ? null : one(row))).filter((row): row is T => row !== null);
}

function kinds(value: unknown): Partial<Record<Kind, number>> | null {
  const row = record(value);
  if (row === null) return null;
  const out: Partial<Record<Kind, number>> = {};
  for (const kind of KINDS) {
    const n = number(row[kind]);
    if (n !== null) out[kind] = n;
  }
  return out;
}

function codes(row: Record<string, unknown>): Codes | null {
  const misses = number(row.misses);
  const first = number(row.first);
  const last = number(row.last);
  if (misses === null || first === null || last === null) return null;
  return { client_name: text(row.client_name), registered: number(row.registered), signed_in: row.signed_in === true,
           misses, first, last };
}

function burn(row: Record<string, unknown>): Burn | null {
  const at = number(row.at);
  if (at === null || !Array.isArray(row.dropped) || row.dropped.length === 0) return null;
  return { at, dropped: row.dropped.map((label) => text(label)) };
}

function callback(row: Record<string, unknown>): Callback | null {
  const at = number(row.at);
  const address = text(row.app_address);
  if (at === null || address === null) return null;
  return { client_name: text(row.client_name), app_address: address, at };
}

/** The answer from `/api/refused`' data; null when the data is no answer at all. */
export function parseRefused(data: unknown): Refused | null {
  const d = record(data);
  if (d === null || (d.state !== "up" && d.state !== "error")) return null;
  const busiest = record(d.busiest);
  const at = busiest === null ? null : number(busiest.at);
  const count = busiest === null ? null : number(busiest.count);
  return {
    state: d.state,
    detail: text(d.detail),
    today: text(d.today),
    day: text(d.day),
    kinds: kinds(d.kinds),
    ended_calls: number(d.ended_calls),
    busiest: at === null || count === null ? null : { at, count },
    codes: list(d.codes, codes),
    burns: list(d.burns, burn),
    callbacks: list(d.callbacks, callback),
    earlier: days(d.earlier),
  };
}

// -- words --------------------------------------------------------------------------------

function count(n: number, one: string, many: string): string {
  return n === 1 ? `1 ${one}` : `${n} ${many}`;
}

/** Each kind's words for its count, as the closed line says them. */
export function kindWords(kind: Kind, n: number): string {
  switch (kind) {
    case "no-sign-in":
      return count(n, "request without a sign-in", "requests without a sign-in");
    case "bad-sign-in":
      return count(n, "bad sign-in request", "bad sign-in requests");
    case "turned-away":
      return count(n, "registration turned away", "registrations turned away");
    case "slowed":
      return count(n, "request slowed for asking too often", "requests slowed for asking too often");
  }
}

/** Each kind's words for its count on its own row, opened. */
export function kindRowWords(kind: Kind, n: number): string {
  return kind === "no-sign-in" ? count(n, "request with no sign-in", "requests with no sign-in") : kindWords(kind, n);
}

export function wrongCodes(n: number): string {
  return count(n, "wrong code", "wrong codes");
}

export function endedCalls(n: number): string {
  return count(n, "call from a sign-in that had ended", "calls from sign-ins that had ended");
}

export const ALL_REFUSED = "all refused";
export const NOTHING_REFUSED = "nothing refused today";

function present(refused: Refused): { kind: Kind; n: number }[] {
  return KINDS.map((kind) => ({ kind, n: refused.kinds?.[kind] ?? 0 })).filter((one) => one.n > 0);
}

function misses(refused: Refused): number {
  return refused.codes.reduce((sum, one) => sum + one.misses, 0);
}

/** Whether the day holds anything Refused draws: a kind, a wrong code, a call from a sign-in
 * that had ended, a callback, or, on an earlier day, a burn. */
export function holdsAny(refused: Refused): boolean {
  return present(refused).length > 0 || refused.codes.length > 0 || (refused.ended_calls ?? 0) > 0
    || refused.callbacks.length > 0 || (isEarlier(refused) && refused.burns.length > 0);
}

/** Whether the answer is of a day before the server's today. */
export function isEarlier(refused: Refused): boolean {
  return refused.day !== null && refused.today !== null && refused.day < refused.today;
}

/** The closed line: the kinds joined, then the wrong codes, then `all refused`; with no kind
 * and no wrong code, the calls from sign-ins that had ended; with nothing, that nothing was
 * refused today. */
export function closedLine(refused: Refused): string {
  const parts = present(refused).map((one) => kindWords(one.kind, one.n));
  const wrong = misses(refused);
  if (wrong > 0) parts.push(wrongCodes(wrong));
  if (parts.length === 0 && (refused.ended_calls ?? 0) > 0) parts.push(endedCalls(refused.ended_calls ?? 0));
  if (parts.length === 0) return NOTHING_REFUSED;
  return `${parts.join(", ")} ${ALL_REFUSED}`;
}

/** The codes a burn dropped, joined: the labels first, then the codes without one. */
export function droppedWords(dropped: readonly (string | null)[]): string {
  const labels = dropped.filter((label): label is string => label !== null);
  const unlabelled = dropped.length - labels.length;
  const parts: string[] = [];
  if (labels.length === 1) parts.push(`${labels[0]}'s code`);
  else if (labels.length > 1) parts.push(`the codes of ${labels.slice(0, -1).join(", ")} and ${labels[labels.length - 1]}`);
  if (unlabelled === 1) parts.push("a code without a label");
  else if (unlabelled > 1) parts.push(`${unlabelled} codes without a label`);
  const verb = labels.length + unlabelled === 1 ? "was" : "were";
  return `${parts.join(" and ")} ${verb} dropped after many wrong codes`;
}

export const ADD_CALLBACK = "Add it in Settings › connector only if you were signing that app in at that time.";
export const REFUSED_FOOT = "Anyone on the internet can knock. None of these reached a tool.";

/** One line of Refused opened: its words, and dim words after them, set off by `joint`. */
export interface RefusedLine {
  key: string;
  text: string;
  note: string | null;
  joint: " · " | " ";
}

function lineOf(key: string, words: string, note: string | null = null, joint: " · " | " " = " "): RefusedLine {
  return { key, text: words, note, joint };
}

/** A line's words whole, as it reads drawn. */
export function lineWords(one: RefusedLine): string {
  return one.note === null ? one.text : `${one.text}${one.joint}${one.note}`;
}

/** When an app registered: `at T` today, else its day's word and then `at T`. */
function registeredAt(at: number, times: Times): string {
  const clock = times.clock(at);
  const near = times.near(at, { words: true });
  return near.endsWith(` ${clock}`) ? `${near.slice(0, -clock.length - 1)} at ${clock}` : `at ${clock}`;
}

/** One client's wrong codes: `all typed by` where it typed every one of the day's, and
 * then when it registered, if that is known, and whether it holds a sign-in. */
function codesLine(one: Codes, alone: boolean, times: Times, key: string): RefusedLine {
  const who = appName(null, one.client_name);
  const typed = alone ? (one.misses === 1 ? `, typed by ${who}` : `, all typed by ${who}`) : ` typed by ${who}`;
  const holds = one.signed_in ? "holds a sign-in" : "holds no sign-in";
  const when = one.registered === null ? null : registeredAt(one.registered, times);
  const note = when === null ? `it ${holds}` : `it registered ${when} and ${holds}`;
  return lineOf(key, `${wrongCodes(one.misses)}${typed}`, note, " · ");
}

/** Refused opened, each line only with its fact: a row per kind, the first with its
 * busiest minute; wrong codes by client; on an earlier day, a line per burn; the calls from
 * sign-ins that had ended; and each callback refused. */
export function refusedLines(refused: Refused, times: Times): RefusedLine[] {
  const out: RefusedLine[] = [];
  present(refused).forEach((one, i) => {
    const busiest = i === 0 && one.kind === "no-sign-in" && refused.busiest !== null
      ? `${refused.busiest.count} of them in one minute at ${times.clock(refused.busiest.at)}` : null;
    out.push(lineOf(`kind:${one.kind}`, kindRowWords(one.kind, one.n), busiest, " · "));
  });
  refused.codes.forEach((one, i) => {
    out.push(codesLine(one, refused.codes.length === 1, times, `codes:${i}`));
  });
  if (isEarlier(refused)) {
    refused.burns.forEach((one, i) => {
      out.push(lineOf(`burn:${i}`, `${times.clock(one.at)} · ${droppedWords(one.dropped)}`));
    });
  }
  if ((refused.ended_calls ?? 0) > 0) out.push(lineOf("ended", endedCalls(refused.ended_calls ?? 0)));
  refused.callbacks.forEach((one, i) => {
    const who = one.client_name === null ? "an app" : `an app that calls itself ${one.client_name}`;
    out.push(lineOf(`callback:${i}`, `${times.clock(one.at)} · ${who} asked to be sent to ${one.app_address}, `
                    + "which isn't on your list", ADD_CALLBACK));
  });
  return out;
}
