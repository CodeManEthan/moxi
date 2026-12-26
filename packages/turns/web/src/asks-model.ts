// What turns' `asks` row reports to Home, as plain data, so the Node tests check it
// directly (ui's `docs/home.md`, "The row contract" and "Items and figures", is the
// contract it fills): the sessions that wait on the person, each one item at `needs` 20.
//
// A session waits when it holds a request open `SHOW_AFTER_S` or more (`ask-words.ts`); it
// counts once, however many it holds. Its item: `key` its claim, `title` its name (the
// name typed in its harness, else the `name` Home's facts give under its claim, else its
// folder and start time, as Live sessions names it), `words` its requests' words, `detail`
// `since` its oldest request, and `href` its page on Sessions, or its row on Live sessions
// where sessions is not installed. Items go oldest request first.
//
// The line: for one session its name, heavy, then ` · asks: git push`; for more, `3
// sessions wait on you`, heavy, then ` · ` and their names. Its time is the oldest
// request's. With no session waiting, or the list or the requests not read, it reports null.

import type { Times } from "/m/ui/client.js";

import { askWords, asksBySession } from "./ask-words.ts";
import type { Interaction } from "./ask-words.ts";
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
  detail: string;
  href: string;
}

export interface Row {
  parts: Part[];
  time: string;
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
 * The row's report: null with no list, a list whose first scan hasn't finished, no
 * requests read (`records` null), or no session waiting. `facts` are Home's facts by
 * claim; `now` the server's time; `hasSessions` whether sessions is installed, so an item
 * links to its page there.
 */
export function asksRow(list: SessionList | null, records: readonly Interaction[] | null,
                        facts: Readonly<Record<string, Named>>, now: number, times: Times,
                        { hasSessions }: { hasSessions: boolean }): Row | null {
  if (list === null || !list.listed || records === null) return null;
  const asks = asksBySession(records, now);
  const counts = new Map<string, number>();
  for (const session of list.sessions) {
    const claim = claimOf(session);
    if (claim !== null) counts.set(claim, (counts.get(claim) ?? 0) + 1);
  }
  const waiting = [];
  for (const session of list.sessions) {
    const claim = claimOf(session);
    const open = session.session_id === null ? undefined : asks.get(session.session_id);
    if (claim === null || counts.get(claim) !== 1 || open === undefined) continue;
    const named = Object.hasOwn(facts, claim) ? facts[claim]?.name : undefined;
    const title = session.typed_name || (oneLine(named) ? named : null) || nameOf(session, now, times);
    const href = hasSessions ? `/m/sessions/${encodeURIComponent(session.harness)}/${encodeURIComponent(session.session_id ?? "")}`
      : `/m/turns/${addressRoute(session.key)}`;
    waiting.push({ at: open[0].opened_at, item: { key: claim, title, words: askWords(open) ?? "",
                                                   detail: since(open[0].opened_at, now, times), href } });
  }
  if (waiting.length === 0) return null;
  waiting.sort((a, b) => a.at - b.at || (a.item.key < b.item.key ? -1 : a.item.key > b.item.key ? 1 : 0));
  const items = waiting.map((one) => one.item);
  const parts: Part[] = items.length === 1
    ? [{ text: items[0].title, heavy: true }, { text: `${DOT}${items[0].words}` }]
    : [{ text: `${items.length} sessions wait on you`, heavy: true },
       { text: `${DOT}${items.map((item) => item.title).join(", ")}` }];
  return { parts, time: since(waiting[0].at, now, times), needs: NEEDS, items };
}
