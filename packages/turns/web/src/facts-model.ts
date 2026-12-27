// What turns' facts components report, as plain data, so the Node tests check it directly:
// `project-facts` to the Projects page (`factsReport`; projects' README, "Facts on the
// Projects page", is the contract it fills) and `session-facts` to Home (`homeFacts`; ui's
// `docs/home.md`, "Facts about another module's things", is the contract it fills).
//
// turns knows each session's folder, not its project, so it names no project: its report
// carries `live`, which says, by session claim, whether each session it can read is in a
// turn. The Projects page joins that onto the lines that claim the same session.
//
// Every fact comes from `/api/sessions` (or its topic `sessions`, which carries the same
// list). A read that failed, was refused, found turns gone or can't be parsed reports
// null, as does a list whose first scan hasn't finished. A session is in `live` only when
// turns can say: it has a harness and a session id, its facts were read under that same
// id, they are one moment (not `stale`), and no run of unread readings is going on. Two
// sessions with one claim are both left out. `in_turn` is the facts' `turn_open`, and
// `state` the panel's word for it (`stateOf`). Home gets the same sessions, each as a fact
// keyed by its claim with `mark` and `words` both that word, `working` or `idle`, and
// `since`, when that state began: while idle the end of the last turn (the session's
// `ended_at`), while working the open turn's start (the facts' `turn_started_at`). With
// neither known the fact has no `since`: turns names no time it did not see. A session
// with a request that has counted `SHOW_AFTER_S` or more (`waitsBySession` in
// `ask-words.ts`) keeps its mark, and its fact says `waiting on you` and `yours: true`,
// `since` the oldest such request opened once its requests are read.

import { WAITING_ON_YOU, waitsBySession } from "./ask-words.ts";
import type { Reads } from "./ask-words.ts";
import type { Feed, Session, SessionList } from "./feed.ts";
import { stateOf } from "./rows-model.ts";

/** The event a facts component dispatches, with its report as the `detail`. */
export const FACTS_EVENT = "moxi-project-facts";
/** The contract's version. */
export const VERSION = 1;
/** Where turns' facts sit among other modules'. */
export const ORDER = 20;
/** How often the component reads `/api/sessions` while the document shows. */
export const READ_MS = 30_000;
/** The most sessions `live` carries; past it the oldest are left out. */
export const LIVE_MAX = 100;

/** What turns says of one session: whether it is in a turn now, and its word for that. */
export interface Live {
  in_turn: boolean;
  state: string;
}

export interface Report {
  version: number;
  order: number;
  /** Always empty: turns names sessions, not projects. */
  projects: Record<string, never>;
  /** By claim, `<harness>/<session id>`, newest first. */
  live: Record<string, Live>;
}

/** The route's value while its last read gave one, else null. */
export function goodValue<V>(feed: Pick<Feed<V>, "value" | "failure" | "gone">): V | null {
  return feed.failure === null && !feed.gone ? feed.value : null;
}

const isText = (value: unknown): value is string => typeof value === "string" && value !== "";

/**
 * The session a row names, as the contract spells a claim: `<harness>/<session id>`, the
 * harness as turns spells it (`claude`, `codex`, `opencode`, `pi`) and the id the harness wrote.
 * Null when either is missing: such a row claims nothing.
 */
export function claimOf(session: Session): string | null {
  return isText(session.harness) && isText(session.session_id) ? `${session.harness}/${session.session_id}` : null;
}

/** What turns says of the session, or null when it can't say now. */
export function liveEntry(session: Session): Live | null {
  const facts = session.facts;
  if (claimOf(session) === null || typeof facts !== "object" || facts === null) return null;
  if (facts.session_id !== session.session_id || facts.stale !== false || session.unread_since !== null) return null;
  if (typeof facts.turn_open !== "boolean") return null;
  const state = stateOf(session);
  return state === null ? null : { in_turn: facts.turn_open, state };
}

/** Every session turns can say of, by claim, in the list's order (newest first), at most
 * `LIVE_MAX`; a claim two rows carry is left out. */
export function liveOf(list: SessionList): Record<string, Live> {
  const counts = new Map<string, number>();
  for (const session of list.sessions) {
    const claim = claimOf(session);
    if (claim !== null) counts.set(claim, (counts.get(claim) ?? 0) + 1);
  }
  const live: Record<string, Live> = {};
  let held = 0;
  for (const session of list.sessions) {
    if (held >= LIVE_MAX) break;
    const claim = claimOf(session);
    if (claim === null || counts.get(claim) !== 1) continue;
    const entry = liveEntry(session);
    if (entry === null) continue;
    live[claim] = entry;
    held += 1;
  }
  return live;
}

/** What the component reports for the list: null when there is none or its first scan
 * hasn't finished, else `live`. */
export function factsReport(list: SessionList | null): Report | null {
  if (list === null || !list.listed) return null;
  return { version: VERSION, order: ORDER, projects: {}, live: liveOf(list) };
}

// -- Home ------------------------------------------------------------------------------------

/** The event the `session-facts` component reports to Home with. */
export const HOME_FACTS_EVENT = "moxi-home-facts";

/** One fact Home reads: by claim, the session's mark, its words, and when that state
 * began; `yours` while the session waits on the person. */
export interface HomeFact {
  key: string;
  mark: "working" | "idle";
  words: string;
  /** An ISO time: the oldest open request's while the session waits on the person, else
   * the last turn's end while idle, the open turn's start while working; absent when
   * turns doesn't know it, or while the requests are not read. */
  since?: string;
  yours?: true;
}

export interface HomeReport {
  facts: HomeFact[];
}

/** When the session's state began, epoch seconds: the open turn's start while `in_turn`,
 * else the last turn's end. Null when turns doesn't know it: an open turn that waits for
 * its tie, or no end seen at this session id. */
export function sinceOf(session: Session, inTurn: boolean): number | null {
  const at = inTurn ? session.facts?.turn_started_at : session.ended_at;
  return typeof at === "number" && Number.isFinite(at) && at > 0 ? at : null;
}

/** What the `session-facts` component reports to Home for the list: null when there is
 * none or its first scan hasn't finished, else a fact for each session in `liveOf`, in
 * its order. `reads` are the requests as read (`ask-words.ts`), null when none waits;
 * `now` the server's time, by which a request has counted long enough to show. */
export function homeFacts(list: SessionList | null, reads: Reads | null = null,
                          now: number | null = null): HomeReport | null {
  if (list === null || !list.listed) return null;
  const byClaim = new Map(list.sessions.map((session) => [claimOf(session), session]));
  const asks = reads === null || now === null ? null : waitsBySession(list.sessions, reads, now);
  const stamp = (at: number): string => new Date(at * 1000).toISOString(); // noqa: MX7 -- a machine stamp in Home's facts
  const facts = Object.entries(liveOf(list)).map(([key, live]): HomeFact => {
    const mark = live.in_turn ? "working" : "idle";
    const session = byClaim.get(key);
    const open = session === undefined ? undefined : asks?.get(session.key);
    if (open !== undefined) {
      const waits: HomeFact = { key, mark, words: WAITING_ON_YOU, yours: true };
      if (open.since !== null) waits.since = stamp(open.since);
      return waits;
    }
    const fact: HomeFact = { key, mark, words: live.state };
    const at = session === undefined ? null : sinceOf(session, live.in_turn);
    if (at !== null) fact.since = stamp(at);
    return fact;
  });
  return { facts };
}
