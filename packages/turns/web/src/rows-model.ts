// What each session's row says on turns' panel, worked out with no DOM so the Node tests
// can read it: the group it goes in, the order inside a group, its name, its since-time,
// its problems and its news, each row's cells in the panel's table and its problem line,
// what a session's open requests (`asks`, the oldest first) add to its state and its news,
// and the counts of the summary line under the page's title. Every word here is
// true in each case the wire value it reads can mean. Every string goes into the page as
// text, never as markup. A time is worded by ui's shared formatter in the shown zone and
// clock, against `now`: the time alone today, else `yesterday`, `tomorrow`, a weekday
// within six days either side, or the date. The formatter is passed in, so the tests read
// the same words in any zone and locale.

import type { Times } from "/m/ui/client.js";

import { askWords, idsOf } from "./ask-words.ts";
import type { Interaction } from "./ask-words.ts";
import type { Agent, Session } from "./feed.ts";
import { displayName } from "./harness-names.ts";

// --- what a session is ----------------------------------------------------------------------

/** The harness as a person names it: `Claude Code`, `Codex`, `OpenCode`, else as turns
 * names it, and `unknown harness` when turns gives none. */
export function harnessName(harness: string): string {
  return harness ? displayName(harness) : "unknown harness";
}

/** Whether only the session's watch is down: its reads answer, so what shows is read on
 * the page server's timer rather than as the session moves. `unread_since` is set for
 * every failed read but the watch's. */
export function isWatchAlone(session: Session): boolean {
  return session.read_error !== null && session.unread_since === null;
}

/** A row's news while only its watch is down: what shows comes from the page server's
 * timer, which reads every session again within 30 s. */
export const READ_ON_TIMER = "read every 30 s";

/** Whether the session waits for its first read: nothing read, nothing failed but maybe
 * the watch. It is not drawn, since any group would state a state not read. */
export function isWaiting(session: Session): boolean {
  return session.facts === null && session.trouble === null
    && (session.read_error === null || isWatchAlone(session));
}

/** One problem: a heavy lead and its reason. */
export interface Problem {
  lead: string;
  reason: string;
}

export const TROUBLE_LEAD = "Its link to Moxi has trouble";
export const UNREAD_LEAD = "Moxi can't read its live state";
/** The reason when the live part answered but its agent list was not whole. */
export const LIST_NOT_WHOLE = "its agent list could not be read whole";
/** The reason when the session did not answer the live read in time. */
export const NO_ANSWER_IN_TIME = "the session did not answer in time";
/** The reason when the session's live read failed: the line to it closed, or it answered
 * with an error or with something that could not be read. */
export const LIVE_READ_FAILED = "the session gave no answer Moxi could use";

/** Why the live part did not read, by the facts' `live_error`: the session did not answer
 * in time, its live read failed, or, when it answered, its agent list was not whole. */
export function liveReason(liveError: string | null): string {
  if (liveError === "timeout") return NO_ANSWER_IN_TIME;
  if (liveError === "failed") return LIVE_READ_FAILED;
  return LIST_NOT_WHOLE;
}

/** The session's problems, in order: the endpoint's trouble, a failed read with why it
 * failed, the live part that did not read (`facts.agents` null) with why. A watch that is
 * down while the reads answer is not one. */
export function problemsOf(session: Session): Problem[] {
  const found: Problem[] = [];
  if (session.trouble !== null) found.push({ lead: TROUBLE_LEAD, reason: session.trouble });
  if (session.read_error !== null && !isWatchAlone(session)) {
    found.push({ lead: UNREAD_LEAD, reason: session.read_error });
  }
  if (session.facts !== null && session.facts.agents === null) {
    found.push({ lead: UNREAD_LEAD, reason: liveReason(session.facts.live_error ?? null) });
  }
  return found;
}

export type Group = "problem" | "idle" | "waiting" | "working";
export const GROUPS: readonly Group[] = ["problem", "waiting", "idle", "working"];

/** The first group that holds for the session, or null while it waits for its first read.
 * It waits while its `asks` lists an id, or, where `asks` is null, while its facts count an
 * open request. */
export function groupOf(session: Session): Group | null {
  if (problemsOf(session).length > 0) return "problem";
  if (session.facts === null) return null;
  const ids = idsOf(session);
  if (ids === null ? (session.facts.interactions ?? 0) > 0 : ids.length > 0) return "waiting";
  return session.facts.turn_open ? "working" : "idle";
}

/** Whether a turn is open, from the facts; null without them. */
export function stateOf(session: Session): "working" | "idle" | null {
  if (session.facts === null) return null;
  return session.facts.turn_open ? "working" : "idle";
}

/** Whether the last ready was raised for the session id the reading was taken under. */
export function isReadyOfId(session: Session): boolean {
  const facts = session.facts;
  const ready = facts?.ready ?? null;
  return facts !== null && ready !== null && ready.session_id !== null
    && ready.session_id === facts.session_id;
}

/**
 * Since when the session has been in its state, a moment turns saw, or null.
 *
 * Working: the open turn's start. Idle: `ended_at` when it is sent, or the later of it and
 * the ready's time when the ready is of the current id; else the ready's time when no turn
 * has run since that ready (turn 0, since the count starts again at each new id); else none.
 */
export function sinceOf(session: Session): number | null {
  const facts = session.facts;
  if (facts === null) return null;
  if (facts.turn_open) return facts.turn_started_at;
  const readyAt = isReadyOfId(session) ? facts.ready?.at ?? null : null;
  if (session.ended_at !== null) {
    return readyAt === null ? session.ended_at : Math.max(session.ended_at, readyAt);
  }
  return facts.turn_number === 0 ? readyAt : null;
}

/** Rows in a group's order: the latest change first, by since-time; rows with none after
 * them, the newest `started` first; ties by `key`. */
export function ordered(sessions: readonly Session[]): Session[] {
  const later = (a: number | null, b: number | null): number =>
    a === b ? 0 : a === null ? 1 : b === null ? -1 : b - a;
  return [...sessions].sort((a, b) =>
    later(sinceOf(a), sinceOf(b)) || later(a.started, b.started)
    || (a.key < b.key ? -1 : a.key > b.key ? 1 : 0));
}

/** One drawn group: its kind, its count's words and its rows in order. */
export interface GroupView {
  group: Group;
  label: string;
  sessions: Session[];
}

/** What a group's count says after its number: `problem` or `problems`, else the group's
 * own word (`waiting`, `idle`, `working`). */
export function groupWord(group: Group, n: number): string {
  if (group === "problem") return n === 1 ? "problem" : "problems";
  return group;
}

/** The label of a group of `n` rows: `1 problem`, `2 problems`, `3 idle`, `1 working`. */
export function groupLabel(group: Group, n: number): string {
  return `${n} ${groupWord(group, n)}`;
}

/** Each group's name on its heading row, before its count. */
export const GROUP_NAMES: Readonly<Record<Group, string>> = {
  problem: "Problems", waiting: "Waiting", idle: "Idle", working: "Working",
};

/** Each group's icon on its heading row: the problem glyph for problems, the session glyph
 * for the rest. */
export const GROUP_ICONS: Readonly<Record<Group, string>> = {
  problem: "problem", waiting: "session", idle: "session", working: "session",
};

/** The groups that have a row, in the panel's order; a session that waits is left out. */
export function groupsOf(sessions: readonly Session[]): GroupView[] {
  const views: GroupView[] = [];
  for (const group of GROUPS) {
    const rows = ordered(sessions.filter((session) => groupOf(session) === group));
    if (rows.length > 0) views.push({ group, label: groupLabel(group, rows.length), sessions: rows });
  }
  return views;
}

/** One count of the summary line under the page's title: its number, set in the text
 * colour, and the words after it. */
export interface Count {
  count: number;
  words: string;
}

/** The phrases of the summary line are joined with this. */
export const DOT = " · ";

/** The summary line: each drawn group's count in the groups' order, which reads `1 problem
 * · 2 waiting · 3 idle · 1 working`; empty with no group. */
export function summaryOf(groups: readonly GroupView[]): Count[] {
  return groups.map((view) => ({ count: view.sessions.length, words: groupWord(view.group, view.sessions.length) }));
}

// --- the name -------------------------------------------------------------------------------

/** The last segment of a folder: `kestrel-web` of `/work/kestrel-web/`. */
export function lastSegment(cwd: string): string {
  const parts = cwd.split(/[\\/]/).filter(Boolean);
  return parts.length === 0 ? cwd : parts[parts.length - 1];
}

/** The row's name by its folder: `kestrel-web · started today 08:20`, the segment alone
 * with no `started`; with no `cwd`, `Claude Code session`, or `A session` when the harness
 * is not named. */
export function folderName(session: Session, now: number, times: Times): string {
  if (session.cwd === null || session.cwd === "") {
    return session.harness ? `${harnessName(session.harness)} session` : "A session";
  }
  const segment = lastSegment(session.cwd);
  return session.started === null ? segment : `${segment} · started ${times.near(session.started, { now, sayToday: true, words: true })}`;
}

/** A launch's name and where, when launcher's entry pairs with the row. */
export interface Launch {
  name: string;
  where: string | null;
}

/** The row's name: the name typed in the harness, else the launch's, else the folder and
 * start time. */
export function nameOf(session: Session, now: number, times: Times, launch: Launch | null = null): string {
  return session.typed_name || launch?.name || folderName(session, now, times);
}

// --- the state ------------------------------------------------------------------------------

/** The State cell: the state of its plain mark, the words after it, and whether those
 * words are set at 600, as a row's that waits on the person are. */
export interface StateCell {
  mark: "running" | "idle" | "yours" | "failed";
  words: string;
  need: boolean;
}

/** The State cell's words on a problem row whose state can't be read. */
export const STATE_NOT_KNOWN = "not known";

const MARKS: Readonly<Record<Group, StateCell["mark"]>> = {
  problem: "failed", waiting: "yours", idle: "idle", working: "running",
};

/** `since 18:52`, the since-time worded, or null without one. */
export function sinceWords(session: Session, now: number, times: Times): string | null {
  const since = sinceOf(session);
  return since === null ? null : `since ${times.near(since, { now, words: true })}`;
}

/** The State cell. Working, idle or waiting: its mark (running, idle, the `yours`
 * diamond) and `working since 18:52`, `idle since 17:35` or `waiting since 18:52`, the
 * word alone without a since-time; a waiting row's words at 600, its time the oldest open
 * request's in `asks`, and none while no request is read. A problem row: the failed mark
 * and the state it has (`idle since 17:35`, `working`), or `not known` without facts. */
export function stateCell(session: Session, group: Group, now: number, times: Times,
                          asks: readonly Interaction[] = []): StateCell {
  const when = sinceWords(session, now, times);
  const worded = (word: string): string => (when === null ? word : `${word} ${when}`);
  if (group === "problem") {
    const state = stateOf(session);
    return { mark: MARKS.problem, words: state === null ? STATE_NOT_KNOWN : worded(state), need: false };
  }
  if (group === "waiting") {
    const words = asks.length === 0 ? group : `${group} since ${times.near(asks[0].opened_at, { now, words: true })}`;
    return { mark: MARKS.waiting, words, need: true };
  }
  return { mark: MARKS[group], words: worded(group), need: false };
}

// --- the news -------------------------------------------------------------------------------

/** turns' own busy rule: no final notice yet, and a state that is still going. */
export function isBusy(agent: Agent): boolean {
  return agent.final !== true && ["pending", "running", "waiting"].includes(agent.state);
}

/** The news, and the `Prompt box` line, for a draft in the box. */
export const DRAFT_NOT_SENT = "draft not sent";

const KINDS: readonly { kind: string; one: string; many: string }[] = [
  { kind: "subagent", one: "subagent busy", many: "subagents busy" },
  { kind: "teammate", one: "teammate busy", many: "teammates busy" },
  { kind: "shell", one: "shell running", many: "shells running" },
];

/** The session's news, each phrase only when true, in the panel's order: busy subagents,
 * teammates, running shells, the busy count when there is no list, and `draft not sent`
 * when turns reads its box and read a draft in it. A box that was not read (`draft` null)
 * is no news here; the opened row says it. No phrase carries an agent's description,
 * which is the agent's own free text: the opened row's `Agents` line has it. */
export function newsOf(session: Session): string[] {
  const news: string[] = [];
  const facts = session.facts;
  if (session.agents !== null) {
    for (const { kind, one, many } of KINDS) {
      const busy = session.agents.entries.filter((agent) => agent.kind === kind && isBusy(agent)).length;
      if (busy === 1) news.push(`1 ${one}`);
      else if (busy > 1) news.push(`${busy} ${many}`);
    }
  } else if (facts !== null && facts.agents !== null && facts.agents > 0) {
    news.push(`${facts.agents} agents busy`);
  }
  if (session.has_box && facts?.draft === true) news.push(DRAFT_NOT_SENT);
  return news;
}

/** The News cell: the words for the open requests in `asks` (`asks: git push`), the
 * news, then `read every 30 s` while only the session's watch is down, joined with ` · `;
 * null with none. */
export function newsCell(session: Session, asks: readonly Interaction[] = []): string | null {
  const asked = askWords(asks);
  const phrases = [...(asked === null ? [] : [asked]), ...newsOf(session),
                   ...(isWatchAlone(session) ? [READ_ON_TIMER] : [])];
  return phrases.length > 0 ? phrases.join(DOT) : null;
}

// --- the row's cells ------------------------------------------------------------------------

/** The table's columns, in order: each one's key and label. Where the box is narrow the
 * page drops Harness first, then Where; the opened row says both. */
export const COLUMNS: readonly { key: "session" | "where" | "state" | "news" | "harness"; label: string }[] = [
  { key: "session", label: "Session" },
  { key: "where", label: "Where" },
  { key: "state", label: "State" },
  { key: "news", label: "News" },
  { key: "harness", label: "Harness" },
];

/** The row's problem line: each problem's lead and its reason, joined with ` · `; null for
 * a row with none. */
export function problemLine(session: Session): string | null {
  const problems = problemsOf(session);
  return problems.length > 0 ? problems.map((problem) => `${problem.lead}${DOT}${problem.reason}`).join(DOT) : null;
}

/** What a session's row of the table shows: its name, the launch's where, its state, its
 * news and its harness, each a cell, and its problem line. Null leaves a cell empty or the
 * problem line out. */
export interface RowCells {
  name: string;
  where: string | null;
  state: StateCell;
  news: string | null;
  harness: string;
  note: string | null;
}

/** The row's cells and problem line; `asks` are the session's open requests. */
export function rowCells(session: Session, group: Group, now: number, times: Times,
                         launch: Launch | null = null, asks: readonly Interaction[] = []): RowCells {
  return {
    name: nameOf(session, now, times, launch),
    where: launch?.where || null,
    state: stateCell(session, group, now, times, asks),
    news: newsCell(session, asks),
    harness: harnessName(session.harness),
    note: problemLine(session),
  };
}
