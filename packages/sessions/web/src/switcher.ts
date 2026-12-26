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
// read failed, is left out. An open request from turns leads its row and puts it first.
//
// Those questions also make the one answer place: `Questions N` at the right of the head
// line opens a pane holding rounds' answers for each running session that has one open,
// grouped by session, and a question that arrives in another session than the one shown
// raises a toast whose `Show` opens that pane.
//
// Every string here goes into the page as text.

import type { Question } from "./activity.ts";
import { askDetail, orderByAsk, WAITING_ON_YOU } from "./asks.ts";
import type { WaitingAsk } from "./asks.ts";
import { isHarness, routeOf } from "./views.ts";
import { busyWords, liveRow, pairsOf, sinceOf } from "./live.ts";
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
  /** The open request's words and time, under the leading state. */
  waiting: { state: string; detail: string | null } | null;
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
  asks?: ReadonlyMap<string, WaitingAsk>;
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
  const entries = ordered(launches);
  const askOf = (entry: RunningEntry) =>
    entry.session_id === null ? undefined : facts.asks?.get(`${entry.harness}/${entry.session_id}`);
  return orderByAsk(entries, askOf).map((entry) => {
    const id = entry.session_id;
    const live = pairs?.get(entry.request_id) ?? null;
    const ask = askOf(entry);
    let busy: string | null = null;
    if (live !== null) {
      busy = ask === undefined ? liveRow(live).words : busyWords(live).join(" · ") || null;
      if (ask === undefined && busy === null && live.facts !== null && !live.facts.turn_open) {
        const since = sinceOf(live);
        busy = since !== null ? `idle since ${when(since)}` : "idle"; // noqa: MX7 -- when is the caller's times text
      }
    }
    return {
      key: entry.request_id,
      route: id !== null && isHarness(entry.harness) ? routeOf({ harness: entry.harness, session: id, agent: null }) : null,
      session: id,
      name: entry.name,
      where: whereText(entry.where) || null,
      busy,
      waiting: ask === undefined ? null : { state: WAITING_ON_YOU, detail: askDetail(ask, when) },
      held: id !== null ? heldOf(facts.roster, id) : null,
      questions: id !== null ? questionWords(facts.questions?.get(id) ?? 0) : null,
      current: id === facts.session && entry.harness === facts.harness,
    };
  });
}

/** A row's name and facts beside its request in the picker: `builder-1 · slot 2 · atlas · question`. */
export function pickWords(row: SwitchRow): string {
  return [row.name, row.where, row.questions !== null ? "question" : null]
    .filter(Boolean).join(" · ");
}

// -- the one answer place -------------------------------------------------------------------

/** The head's button that opens the one answer place, the pane's title, and the toast's
 * action. */
export const QUESTIONS_LABEL = "Questions";
export const QUESTIONS_TITLE = "Questions from every session";
export const SHOW = "Show";
export const OPEN_THREAD = "Open its thread";

/** One running session's open questions: the name comms binds to it now, since when, and
 * the questions rounds holds open for that name since then. */
export interface Asked {
  qualified: string;
  since: number;
  questions: readonly Question[];
}

/** How many questions each running session holds open, by session id. */
export function questionCounts(asked: ReadonlyMap<string, Asked>): Map<string, number> {
  return new Map([...asked].map(([session, one]) => [session, one.questions.length]));
}

/** How many questions every running session holds open together. */
export function openCount(asked: ReadonlyMap<string, Asked>): number {
  let count = 0;
  for (const one of asked.values()) count += one.questions.length;
  return count;
}

/** The pane's line under its title: how many are open and how they are sent, or that
 * none is. */
export function questionsLine(count: number): string {
  if (count <= 0) return "No running session has an open question.";
  return `${count} open. Pick answers, then send each session's together. No session waits on them.`;
}

/** One running session's group in the pane: the launch's name and where it runs, the
 * page's route for its session, and the name and time rounds' answers are placed with. */
export interface AskGroup {
  key: string;
  session: string;
  name: string;
  where: string | null;
  route: string | null;
  qualified: string;
  since: number;
  /** Whether it is the session this page shows. */
  current: boolean;
}

/** The pane's groups: each running launch whose session holds an open question, in the
 * running group's order. */
export function askGroups(launches: readonly RunningEntry[] | null, asked: ReadonlyMap<string, Asked> | null,
                          shown: { harness: string; session: string }): AskGroup[] {
  if (launches === null || asked === null) return [];
  const seen = new Set<string>();
  return ordered(launches).flatMap((entry) => {
    const id = entry.session_id;
    const one = id !== null ? asked.get(id) : undefined;
    if (id === null || one === undefined || !one.questions.length || seen.has(id)) return [];
    seen.add(id);
    return [{
      key: `${id}|${one.qualified}|${one.since}`, // noqa: MX7 -- a key
      session: id,
      name: entry.name,
      where: whereText(entry.where) || null,
      route: isHarness(entry.harness) ? routeOf({ harness: entry.harness, session: id, agent: null }) : null,
      qualified: one.qualified,
      since: one.since,
      current: id === shown.session && entry.harness === shown.harness,
    }];
  });
}

/** A question that arrived in a running session other than the one shown: the launch's
 * name and the question's id. */
export interface Arrival {
  name: string;
  id: string;
}

/** The questions open in `after` that were not in `before`, in sessions other than the
 * one shown and read in `before` too; none on the first read (`before` null), which only
 * says what is open. A session `before` did not read (its read failed, or it held no
 * name) raises none on this read, since what it holds open may be old. rounds lists one
 * question under more than one name (who asked it, its round's lead), so a question
 * `before` held in another session than the one shown is not new; one it held only in
 * the session shown still is, since the sessions are read one by one and a question that
 * arrives between two of them is in the one read later first. */
export function arrivals(before: ReadonlyMap<string, Asked> | null, after: ReadonlyMap<string, Asked>,
                         launches: readonly RunningEntry[] | null,
                         shown: { harness: string; session: string }): Arrival[] {
  if (before === null || launches === null) return [];
  const known = new Set<string>();
  for (const [id, one] of before) {
    if (id === shown.session) continue;
    for (const question of one.questions) known.add(`${question.holder}/${question.id}`);
  }
  const found: Arrival[] = [];
  for (const entry of ordered(launches)) {
    const id = entry.session_id;
    if (id === null || (id === shown.session && entry.harness === shown.harness) || !before.has(id)) continue;
    for (const question of after.get(id)?.questions ?? []) {
      const key = `${question.holder}/${question.id}`;
      if (known.has(key)) continue;
      known.add(key);
      found.push({ name: entry.name, id: question.id });
    }
  }
  return found;
}

/** The toast for an arrival: `kestrel asks a question, Q2`. */
export function askWords(arrival: Arrival): string {
  return `${arrival.name} asks a question, ${arrival.id}`;
}
