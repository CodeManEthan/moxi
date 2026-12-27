// What turns' `asks` row reports to Home, as plain data, so the Node tests check it
// directly (ui's `docs/home.md`, "The row contract" and "Items and figures", is the
// contract it fills): the sessions that wait on the person, each one item at `needs` 20.
//
// A session waits when it holds a request that has counted `SHOW_AFTER_S` or more
// (`waitsBySession` in `ask-words.ts`); it counts once, however many it holds. Its item:
// `key` its claim, `title` its name (the name typed in its harness, else the `name` Home's
// facts give under its claim, else its folder and start time, as Live sessions names it),
// `words` its requests' words, `waiting on you` while they are not read, `detail` `since`
// its oldest request once it is read, and `href` its page on Sessions, or its row on Live
// sessions where sessions is not installed. Items go by the moment their oldest request
// counts from.
//
// The line: for one session its name, heavy, then ` · asks: git push`; for more, `3
// sessions wait on you`, heavy, then ` · ` and their names. Its time is the oldest
// request's, given only when every item has a `detail`. With no session waiting, or the
// list not read, it reports null.

import type { Times } from "/m/ui/client.js";

import { askWords, WAITING_ON_YOU, waitsBySession } from "./ask-words.ts";
import type { Reads } from "./ask-words.ts";
import { claimOf } from "./facts-model.ts";
import type { SessionList } from "./feed.ts";
import { addressRoute } from "./frame-model.ts";
import { DOT, nameOf } from "./rows-model.ts";

/** Where a waiting session stands on Home's `needs` scale: something waits for the user. */
export const NEEDS = 20;

/** A fact Home hands the row, by claim: only the `name` is read. */
export interface Named {
  name?: unknown;
}

export interface Part {
  text: string;
  heavy?: true;
}

export interface Item {
  key: string;
  title: string;
  words: string;
  /** `since 14:02`; absent while the session's requests are not read. */
  detail?: string;
  href: string;
}

export interface Row {
  parts: Part[];
  /** Absent while some item has no `detail`. */
  time?: string;
  needs: number;
  items: Item[];
}

const oneLine = (value: unknown): value is string => typeof value === "string" && value.trim() !== ""
  && !/[\r\n]/.test(value);

/** `since 14:02`, the moment worded against `now`. */
function since(at: number, now: number, times: Times): string {
  return `since ${times.near(at, { now, words: true })}`;
}

/**
 * The row's report: null with no list, a list whose first scan hasn't finished, or no
 * session waiting. `reads` are the requests as read (`ask-words.ts`); `facts` are Home's
 * facts by claim; `now` the server's time; `hasSessions` whether sessions is installed, so
 * an item links to its page there.
 */
export function asksRow(list: SessionList | null, reads: Reads,
                        facts: Readonly<Record<string, Named>>, now: number, times: Times,
                        { hasSessions }: { hasSessions: boolean }): Row | null {
  if (list === null || !list.listed) return null;
  const asks = waitsBySession(list.sessions, reads, now);
  const counts = new Map<string, number>();
  for (const session of list.sessions) {
    const claim = claimOf(session);
    if (claim !== null) counts.set(claim, (counts.get(claim) ?? 0) + 1);
  }
  const waiting = [];
  for (const session of list.sessions) {
    const claim = claimOf(session);
    const open = asks.get(session.key);
    if (claim === null || counts.get(claim) !== 1 || open === undefined) continue;
    const named = Object.hasOwn(facts, claim) ? facts[claim]?.name : undefined;
    const title = session.typed_name || (oneLine(named) ? named : null) || nameOf(session, now, times);
    const href = hasSessions ? `/m/sessions/${encodeURIComponent(session.harness)}/${encodeURIComponent(session.session_id ?? "")}`
      : `/m/turns/${addressRoute(session.key)}`;
    const item: Item = { key: claim, title, words: askWords(open.records) ?? WAITING_ON_YOU, href };
    if (open.since !== null) item.detail = since(open.since, now, times);
    waiting.push({ at: open.from ?? now, since: open.since, item });
  }
  if (waiting.length === 0) return null;
  waiting.sort((a, b) => a.at - b.at || (a.item.key < b.item.key ? -1 : a.item.key > b.item.key ? 1 : 0));
  const items = waiting.map((one) => one.item);
  const parts: Part[] = items.length === 1
    ? [{ text: items[0].title, heavy: true }, { text: `${DOT}${items[0].words}` }]
    : [{ text: `${items.length} sessions wait on you`, heavy: true },
       { text: `${DOT}${items.map((item) => item.title).join(", ")}` }];
  const row: Row = { parts, needs: NEEDS, items };
  const first = waiting[0].since;
  if (first !== null && waiting.every((one) => one.since !== null)) row.time = since(first, now, times);
  return row;
}
