// Turns' open requests as cards and as summaries for the desk's rows.
import { agentName, requestOrigin } from "./acp-model.ts";
import type { Interaction, LiveSession } from "./acp-model.ts";
import { whereText } from "./running.ts";
import type { RunningEntry } from "./running.ts";
import { charCount, cutAt } from "./views.ts";

const GRACE_S = 1;
const TITLE_CHARS = 80;
export const WAITING_ON_YOU = "waiting on you";
const SEVERAL = "has several requests";

export interface WaitingAsk {
  words: string | null;
  since: number | null;
}

export interface AskCard {
  request: Interaction;
  session: LiveSession | null;
  agent: string | null;
  route: string | null;
}

/** What a paired phone's Sessions page says once turns has answered that no request is
 * open, and when its read of them failed. */
export const NO_ASKS = "No agent is waiting on you.";
export const ASKS_UNREAD = "Can't read what is waiting on you right now.";

/** The line a paired phone shows where the waiting list has no card to draw.
 * `interactions` is what turns said of the open requests: undefined before it answered,
 * null when its read failed. With a card to draw, and before an answer, there is none. */
export function phoneWaitingLine(interactions: readonly Interaction[] | null | undefined,
                                 cards: number): string | null {
  if (cards > 0 || interactions === undefined) return null;
  return interactions === null ? ASKS_UNREAD : NO_ASKS;
}

export const inWindow = (one: Interaction): boolean => one.options.length === 0 && one.schema === null;

export function windowPlace(session: LiveSession | null, launches: readonly RunningEntry[]): string {
  if (session === null) return "";
  const matches = launches.filter((one) => one.harness === session.harness && one.session_id === session.session_id);
  return matches.length === 1 ? whereText(matches[0].where) : "";
}

export const askKey = (sessionKey: string | null, ask: string): string => JSON.stringify([sessionKey, ask]);

const sessionRoute = (session: LiveSession): string => `${session.harness}/${session.session_id}`;

/** The Sessions route and the launcher place cannot identify an endpoint. */
function ambiguousRoutes(sessions: readonly LiveSession[]): Set<string> {
  const seen = new Set<string>();
  const ambiguous = new Set<string>();
  for (const session of sessions) {
    const route = sessionRoute(session);
    if (seen.has(route)) ambiguous.add(route);
    seen.add(route);
  }
  return ambiguous;
}

/** As turns words the requests a session holds open. Only the first line of a title
 * belongs on a row. The ellipsis fits within the title's character limit. */
export function askWords(records: readonly Pick<Interaction, "detail" | "title">[]): string | null {
  if (records.length === 0) return null;
  if (records.length > 1) return SEVERAL;
  const one = records[0];
  const line = (one.detail.title?.trim() || one.title).trim().split(/\r?\n/, 1)[0].trim();
  const title = charCount(line) <= TITLE_CHARS ? line : cutAt(line, TITLE_CHARS - 1).trimEnd() + "…";
  return title === "" ? WAITING_ON_YOU : `asks: ${title}`;
}

export function askDetail(ask: WaitingAsk, when: (at: number) => string): string | null {
  if (ask.since === null) return null;
  const since = `since ${when(ask.since)}`; // noqa: MX7 -- when is the caller's times text
  return ask.words === null || ask.words === WAITING_ON_YOU ? since : `${ask.words} · ${since}`;
}

/** Listed IDs select the cards, with answerable records from interactions when
 * ask details are missing. Sessions without IDs use the interaction list. */
export function waitingCards(sessions: readonly LiveSession[], interactions: readonly Interaction[],
                             records: ReadonlyMap<string, Interaction>): AskCard[] {
  const cards: AskCard[] = [];
  const ambiguous = ambiguousRoutes(sessions);
  const routeOf = (session: LiveSession | null): string | null => {
    if (!session?.harness) return null;
    const route = sessionRoute(session);
    return ambiguous.has(route) ? null : route;
  };
  const answerable = new Map<string, Interaction>();
  for (const request of interactions) {
    if (request.closed_at !== null) continue;
    const matches = sessions.filter((one) => request.session_key == null
      ? one.session_id === request.session_id : one.key === request.session_key);
    const owner = matches.length === 1 ? matches[0] : null;
    if (owner?.asks?.includes(request.interaction) && !inWindow(request)) {
      answerable.set(askKey(owner.key, request.interaction), request);
    }
    if (matches.length > 0 && matches.every((one) => one.asks !== null)) continue;
    const origin = requestOrigin(sessions, request);
    if (origin.session?.asks != null) continue;
    cards.push({ request, ...origin, route: routeOf(origin.session) });
  }
  for (const session of sessions) {
    for (const id of session.asks ?? []) {
      const key = askKey(session.key, id);
      const request = records.get(key) ?? answerable.get(key);
      if (request === undefined) continue;
      cards.push({ request, session, agent: agentName(session.agents, request.agent_id), route: routeOf(session) });
    }
  }
  return cards.sort((a, b) => a.request.opened_at - b.request.opened_at);
}

/** Each unambiguous route waits once. Without a record, a listed ID uses its
 * last known opening time or the time the page first saw it. */
export function waitingAsks(sessions: readonly LiveSession[], cards: readonly AskCard[],
                            askTimes: ReadonlyMap<string, number>,
                            interactions: readonly Interaction[] | null | undefined, now: number) {
  const bySession = new Map<LiveSession, Interaction[]>();
  for (const { request, session } of cards) {
    if (session === null) continue;
    const requests = bySession.get(session);
    if (requests === undefined) bySession.set(session, [request]);
    else requests.push(request);
  }
  const rows = new Map<string, WaitingAsk>();
  const ambiguous = ambiguousRoutes(sessions);
  let next = Infinity;
  for (const session of sessions) {
    const { harness, asks } = session;
    if (harness === "") continue;
    const key = sessionRoute(session);
    if (ambiguous.has(key)) continue;
    if (asks === null && interactions === null && (session.interactions ?? 0) > 0) {
      rows.set(key, { words: null, since: null });
      continue;
    }
    const requests = bySession.get(session) ?? [];
    const known = new Map(requests.map((request) => [request.interaction, request]));
    const dates = asks === null
      ? requests.map((request) => request.opened_at)
      : asks.map((id) => known.get(id)?.opened_at ?? askTimes.get(askKey(session.key, id)) ?? now);
    for (const at of dates) {
      if (at + GRACE_S > now) next = Math.min(next, at + GRACE_S);
    }
    if (!dates.some((at) => at + GRACE_S <= now)) continue;
    const visible = requests.filter((request) => request.opened_at + GRACE_S <= now);
    const complete = asks === null || asks.every((id) => known.has(id));
    rows.set(key, complete
      ? { words: askWords(visible), since: Math.min(...visible.map((request) => request.opened_at)) }
      : { words: null, since: null });
  }
  return { rows, next: Number.isFinite(next) ? next : null };
}

/** Waiting rows first, oldest first. With no ask time, retain the input order after
 * dated waits. The input order also breaks ties and orders every other row. */
export function orderByAsk<Row>(rows: Row[], askOf: (row: Row) => WaitingAsk | undefined): Row[] {
  const rank = (one: Row): number => {
    const ask = askOf(one);
    return ask === undefined ? Infinity : ask.since ?? Number.MAX_VALUE;
  };
  return rows.sort((a, b) => rank(a) - rank(b));
}
