// Who is in slots' server's slots, as the warning before its Stop or Restart names them at
// the desk, worked out with no DOM so the Node tests can drive it. Every string here goes
// into the page as text.
//
// `/api/ends` gives each session's slot and the label slots keeps for it. With launcher
// installed, the page also reads launcher's `/api/running` when the warning is asked for,
// and a session takes the name of the one running launch whose `where` is that slot
// (`where.target` `slot`, `where.slot` its number); two launches on one slot name none.
// With turns installed too, it reads turns' `/api/sessions`, and the launch's harness and
// session id say from the session with that claim whether it is in a turn now, by the rule
// turns' own facts keep: the facts were read under that same id, they are one moment (not
// `stale`), no run of unread readings goes on, `turn_open` is a bool, and no other session
// carries the claim. A read that failed, didn't answer in time or can't be parsed names
// nothing: the session reads as `/api/ends` gives it, or, without turns' word, by the
// launch's name alone.
//
// None of this changes the count the warning shows or what its press sends: those come
// from `/api/ends` alone (`slotsConfirm`). The phone reads neither route.

import type { When } from "./facts.ts";
import { timeWords } from "./list-model.ts";

/** The route launcher's running launches are read from, relative to its page. */
export const RUNNING_PATH = "api/running";
/** The route turns' sessions are read from, relative to its page. */
export const SESSIONS_PATH = "api/sessions";
/** The longest the warning waits for either read, in milliseconds, counted from when the
 * slots' own read starts beside them. */
export const NAMES_WAIT_MS = 1500;

/** The running launch that holds a slot. */
export interface SlotLaunch {
  /** What launcher calls the launch. */
  name: string;
  /** Its harness and session id; null where launcher gives none. */
  harness: string | null;
  session: string | null;
  /** How many of its subagents are busy, by launcher's `waits`; 0 when it says none. */
  busy: number;
  /** When its session's latest message was, launcher's `activity.at`; null when unknown. */
  at: string | null;
}

/** The running launches by the slot they hold. */
export type InSlots = ReadonlyMap<number, SlotLaunch>;
/** Whether each session is in a turn now, by `<harness>/<session id>`. */
export type Turns = ReadonlyMap<string, boolean>;

type Obj = Record<string, unknown>;

const isObj = (value: unknown): value is Obj =>
  typeof value === "object" && value !== null && !Array.isArray(value);
const text = (value: unknown): string | null =>
  (typeof value === "string" && value.trim() !== "" ? value.trim() : null);
const claimOf = (harness: string, session: string): string => `${harness}/${session}`;

/** The slot a launch's `where` names, or null for one not in a slot. */
function slotOf(where: unknown): number | null {
  if (!isObj(where) || text(where.target) !== "slot") return null;
  const slot = text(where.slot);
  return slot !== null && /^\d+$/.test(slot) ? Number(slot) : null;
}

/** How many subagents launcher's `waits` says are busy. */
function busyOf(waits: unknown): number {
  if (!isObj(waits) || waits.kind !== "subagents" || !Number.isInteger(waits.count)) return 0;
  return Math.max(0, waits.count as number);
}

/**
 * The running launches from a value of launcher's `/api/running`, by the slot each holds.
 * A slot two launches claim holds none, and so does one whose launch has no name. A
 * value whose state is not `up` holds none. Null for a body that is not such a value.
 */
export function parseInSlots(data: unknown): InSlots | null {
  if (!isObj(data) || !Array.isArray(data.sessions)) return null;
  const found = new Map<number, SlotLaunch | null>();
  if (data.state !== "up") return new Map();
  for (const entry of data.sessions) {
    if (!isObj(entry)) continue;
    const slot = slotOf(entry.where);
    if (slot === null) continue;
    const name = text(entry.name);
    const launch = name === null ? null : {
      name: name.replace(/\s+/g, " "), harness: text(entry.harness), session: text(entry.session_id),
      busy: busyOf(entry.waits), at: isObj(entry.activity) ? text(entry.activity.at) : null,
    };
    found.set(slot, found.has(slot) ? null : launch);
  }
  const held = new Map<number, SlotLaunch>();
  for (const [slot, launch] of found) if (launch !== null) held.set(slot, launch);
  return held;
}

/**
 * Whether each session turns lists is in a turn now, by its claim, from a value of turns'
 * `/api/sessions`: only those whose facts can be trusted (see the head of this file). A
 * list whose first scan hasn't finished says of none. Null for a body that is not such a
 * value.
 */
export function parseTurns(data: unknown): Turns | null {
  if (!isObj(data) || !Array.isArray(data.sessions) || typeof data.listed !== "boolean") return null;
  const turns = new Map<string, boolean>();
  if (!data.listed) return turns;
  const counts = new Map<string, number>();
  const claims = data.sessions.map((session) => {
    if (!isObj(session)) return null;
    const harness = text(session.harness);
    const id = text(session.session_id);
    if (harness === null || id === null) return null;
    const claim = claimOf(harness, id);
    counts.set(claim, (counts.get(claim) ?? 0) + 1);
    return claim;
  });
  data.sessions.forEach((session, i) => {
    const claim = claims[i];
    if (claim === null || counts.get(claim) !== 1 || !isObj(session)) return;
    const facts = session.facts;
    if (!isObj(facts) || facts.session_id !== session.session_id || facts.stale !== false
        || session.unread_since !== null || typeof facts.turn_open !== "boolean") return;
    turns.set(claim, facts.turn_open);
  });
  return turns;
}

const plural = (n: number, one: string, many: string): string => `${n} ${n === 1 ? one : many}`;

/**
 * What the warning says of the session in `slot` held by `launch`: `<name> in slot 4`,
 * then, by turns' word, `, working` (with `, 2 subagents busy` while launcher says so)
 * or `, last active 18:52` (launcher's `activity.at`, through the page's time words).
 * Without turns' word (turns absent, its read failed, the launch has no session id, or
 * the facts can't be trusted) the name stands alone.
 */
export function slotWords(slot: number, launch: SlotLaunch, turns: Turns | null, when: When): string {
  const base = `${launch.name} in slot ${slot}`;
  if (turns === null || launch.harness === null || launch.session === null) return base;
  const inTurn = turns.get(claimOf(launch.harness, launch.session));
  if (inTurn === undefined) return base;
  if (inTurn) return launch.busy ? `${base}, working, ${plural(launch.busy, "subagent", "subagents")} busy` : `${base}, working`;
  const at = timeWords(launch.at, when);
  return at === null ? base : `${base}, last active ${at}`;
}

/** The words for each slot a running launch holds, for `slotsConfirm`; empty with nothing
 * read. */
export function slotNames(inSlots: InSlots | null, turns: Turns | null, when: When): Map<number, string> {
  const named = new Map<number, string>();
  if (inSlots === null) return named;
  for (const [slot, launch] of inSlots) named.set(slot, slotWords(slot, launch, turns, when));
  return named;
}
