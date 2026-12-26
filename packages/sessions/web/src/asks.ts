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
}

export const inWindow = (one: Interaction): boolean => one.options.length === 0 && one.schema === null;

export function windowPlace(session: LiveSession | null, launches: readonly RunningEntry[]): string {
  if (session === null) return "";
  const matches = launches.filter((one) => one.harness === session.harness && one.session_id === session.session_id);
  return matches.length === 1 ? whereText(matches[0].where) : "";
}

export const askKey = (sessionKey: string | null, ask: string): string => JSON.stringify([sessionKey, ask]);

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

/** The legacy interaction list also supplies cards while the first session read
 * is out. Once a session reports ask IDs, those IDs select its cards. */
export function waitingCards(sessions: readonly LiveSession[], interactions: readonly Interaction[],
                             records: ReadonlyMap<string, Interaction>): AskCard[] {
  const cards: AskCard[] = [];
  for (const request of interactions) {
    if (request.closed_at !== null) continue;
    const matches = sessions.filter((one) => request.session_key == null
      ? one.session_id === request.session_id : one.key === request.session_key);
    if (matches.length > 0 && matches.every((one) => one.asks !== null)) continue;
    const origin = requestOrigin(sessions, request);
    if (origin.session?.asks != null) continue;
    cards.push({ request, ...origin });
  }
  for (const session of sessions) {
    for (const id of session.asks ?? []) {
      const request = records.get(askKey(session.key, id));
      if (request === undefined) continue;
      cards.push({ request, session, agent: agentName(session.agents, request.agent_id) });
    }
  }
  return cards.sort((a, b) => a.request.opened_at - b.request.opened_at);
}

/** Each session waits once. While dates are missing for listed IDs, the grace
 * period starts when the page saw the ID and the row has no request text. */
export function waitingAsks(sessions: readonly LiveSession[], cards: readonly AskCard[],
                            seen: ReadonlyMap<string, number>,
                            interactions: readonly Interaction[] | null | undefined, now: number) {
  const bySession = new Map<LiveSession, Interaction[]>();
  for (const { request, session } of cards) {
    if (session === null) continue;
    const requests = bySession.get(session);
    if (requests === undefined) bySession.set(session, [request]);
    else requests.push(request);
  }
  const rows = new Map<string, WaitingAsk>();
  let next = Infinity;
  for (const session of sessions) {
    const { harness, session_id, asks } = session;
    if (harness === "") continue;
    const key = `${harness}/${session_id}`;
    if (asks === null && interactions === null && (session.interactions ?? 0) > 0) {
      rows.set(key, { words: null, since: null });
      continue;
    }
    const requests = bySession.get(session) ?? [];
    const known = new Map(requests.map((request) => [request.interaction, request]));
    const dates = asks === null
      ? requests.map((request) => request.opened_at)
      : asks.map((id) => known.get(id)?.opened_at ?? seen.get(askKey(session.key, id)) ?? now);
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
