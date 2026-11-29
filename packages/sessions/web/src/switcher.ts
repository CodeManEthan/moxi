// The running sessions as a session's page lists them beside its thread, worked out with
// no DOM so the Node tests can read it: the `Running` column at the left at a desk's
// width, the `Session` picker in its place on a narrow screen.
//
// The rows are launcher's running launches, in the list's running group's order: a
// session started by hand, which launcher didn't launch, gets none. Each row says the
// launch's name and where it runs (launcher), what turns says is busy, or since when it is
// idle (turns, at the desk), the mail held for the name comms' live binding gives the
// session (comms' roster), and its open questions, which never block it (rounds' read of
// that name since the session took it). A fact whose module is not installed, or whose
// read failed, is left out.
//
// Every string here goes into the page as text.

import { isHarness, routeOf } from "./views.ts";
import { liveRow, pairsOf, sinceOf } from "./live.ts";
import type { Live } from "./live.ts";
import { ordered, whereText } from "./running.ts";
import type { RunningEntry } from "./running.ts";

const isRow = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);

/** The column's label, and the picker's. */
export const RUNNING_LABEL = "Running";
export const PICK_LABEL = "Session";

/** One running launch as the switcher draws it. A null is a piece left out. */
export interface SwitchRow {
  /** The launch's request id. */
  key: string;
  /** The page's route for the launch's session; null while launcher has no session id
   * for it, or for a harness the page has no view for. */
  route: string | null;
  /** The session id launcher's state component is placed for; null with none. */
  session: string | null;
  /** The launch's name and where it runs (`slot 2 · atlas`). */
  name: string;
  where: string | null;
  /** `working · 1 subagent busy`, or `idle since 14:31`. */
  busy: string | null;
  /** `1 held`. */
  held: string | null;
  /** `1 question · not blocking`. */
  questions: string | null;
  /** Whether it is the session this page shows. */
  current: boolean;
}

/** What the rows are made from; null for each fact not read. */
export interface SwitchFacts {
  launches: readonly RunningEntry[] | null;
  /** The page's session. */
  harness: string;
  session: string;
  live: Live | null;
  roster: unknown;
  /** Open questions by session id, from rounds' read of the name bound to it. */
  questions: ReadonlyMap<string, number> | null;
}

/** The name comms' live binding gives `session`, and how many messages wait for it; null
 * where the roster isn't one, or no live row holds the session. */
export function boundOf(roster: unknown, session: string): { qualified: string; waiting: number } | null {
  if (!isRow(roster) || roster.state !== "up" || !Array.isArray(roster.rows) || !Array.isArray(roster.waiting)) return null;
  const row = roster.rows.filter(isRow).find((one) => one.live === true && one.session_id === session);
  if (row === undefined || typeof row.qualified !== "string") return null;
  const waiting = roster.waiting.filter(isRow).find((one) => one.qualified === row.qualified);
  const count = typeof waiting?.count === "number" && Number.isFinite(waiting.count) ? waiting.count : 0;
  return { qualified: row.qualified, waiting: count };
}

/** `1 held`: the mail waiting for the name comms' live binding gives `session`; null with
 * none. */
export function heldOf(roster: unknown, session: string): string | null {
  const bound = boundOf(roster, session);
  return bound !== null && bound.waiting > 0 ? `${bound.waiting} held` : null;
}

/** `1 question · not blocking`; null with none. */
export function questionWords(count: number): string | null {
  if (count <= 0) return null;
  return `${count === 1 ? "1 question" : `${count} questions`} · not blocking`;
}

/** The switcher's rows, one per running launch, in the running group's order; none where
 * launcher's launches were not read. `when` words a time. */
export function switchRows(facts: SwitchFacts, when: (at: number) => string): SwitchRow[] {
  const launches = facts.launches;
  if (launches === null) return [];
  const pairs = facts.live !== null ? pairsOf(launches, facts.live) : null;
  return ordered(launches).map((entry) => {
    const id = entry.session_id;
    const live = pairs?.get(entry.request_id) ?? null;
    let busy: string | null = null;
    if (live !== null) {
      busy = liveRow(live).words;
      if (busy === null && live.facts !== null && !live.facts.turn_open) {
        const since = sinceOf(live);
        busy = since !== null ? `idle since ${when(since)}` : "idle";
      }
    }
    return {
      key: entry.request_id,
      route: id !== null && isHarness(entry.harness) ? routeOf({ harness: entry.harness, session: id, agent: null }) : null,
      session: id,
      name: entry.name,
      where: whereText(entry.where) || null,
      busy,
      held: id !== null ? heldOf(facts.roster, id) : null,
      questions: id !== null ? questionWords(facts.questions?.get(id) ?? 0) : null,
      current: id === facts.session && entry.harness === facts.harness,
    };
  });
}

/** A row as the picker's option says it: `builder-1 · slot 2 · atlas · question`. */
export function pickWords(row: SwitchRow): string {
  return [row.name, row.where, row.questions !== null ? "question" : null].filter(Boolean).join(" · ");
}
