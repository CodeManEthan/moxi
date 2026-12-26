// The desk's row summary of turns' open interactions.
import type { Interaction } from "./acp-model.ts";
import { uniqueLiveById } from "./live.ts";
import type { Live } from "./live.ts";
import { charCount, cutAt } from "./views.ts";

const GRACE_S = 1;
const TITLE_CHARS = 80;
export const WAITING_ON_YOU = "waiting on you";
const SEVERAL = "has several requests";

export interface WaitingAsk {
  words: string | null;
  since: number | null;
}

export interface AskRows {
  interactions: readonly Interaction[] | null | undefined;
  now: number;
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

/** Each harness/session waits once, from its oldest visible request. The records
 * carry a bare id, so text needs one live owner. Before an interactions read
 * answers there is no summary. With a failure and no snapshot, use each live row's own count. */
export function waitingAsks(interactions: readonly Interaction[] | null | undefined,
                            live: Live | null, now: number): Map<string, WaitingAsk> {
  const waiting = new Map<string, WaitingAsk>();
  if (interactions === null) {
    for (const one of live?.sessions ?? []) {
      if (one.session_id !== null && one.harness !== "" && (one.facts?.interactions ?? 0) > 0) {
        waiting.set(`${one.harness}/${one.session_id}`, { words: null, since: null });
      }
    }
  }
  if (!interactions?.length || live === null) return waiting;
  const owners = uniqueLiveById(live.sessions);
  for (const one of interactions) {
    if (one.session_id === null || one.closed_at !== null || one.opened_at + GRACE_S > now) continue;
    const owner = owners.get(one.session_id);
    if (owner === undefined || owner.harness === "") continue;
    const key = `${owner.harness}/${one.session_id}`;
    const prior = waiting.get(key);
    waiting.set(key, prior === undefined
      ? { words: askWords([one]), since: one.opened_at }
      : { words: SEVERAL, since: Math.min(prior.since ?? one.opened_at, one.opened_at) });
  }
  return waiting;
}

/** When the next open request is old enough to show, on the same clock as `now`. */
export function nextAskAt(interactions: readonly Interaction[], now: number): number | null {
  let next = Infinity;
  for (const one of interactions) {
    const at = one.opened_at + GRACE_S;
    if (one.session_id !== null && one.closed_at === null && at > now) next = Math.min(next, at);
  }
  return Number.isFinite(next) ? next : null;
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
