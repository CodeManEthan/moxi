// What rounds' `session-facts` component reports to Home, worked out with no DOM so the
// Node tests can read it. ui's `docs/home.md`, "Facts about another module's things", is
// the contract it fills.
//
// Every fact comes from the board's `work` (`/api/rounds`, or its topic `rounds`, which
// carries the same board): one per key, a session's claim `<harness>/<session id>` for the
// build it holds, or `@<name>` for a lead, each with `work`, its line and where it links.
// A build links to its step on the Rounds page, a round to the round, and the rest to the
// page itself. A read that failed, found rounds gone or can't be parsed, and a board in
// `state` `error`, report null.

import type { Feed } from "./feed.ts";
import { addressRoute } from "./model.ts";

/** The event the component reports to Home with. */
export const HOME_FACTS_EVENT = "moxi-home-facts";
/** The Rounds page, where every fact links. */
export const PAGE = "/m/rounds/";

/** What one session or lead works on, as the board's `work` gives it. */
export interface Work {
  key: string;
  text: string;
  round: string | null;
  column: string | null;
  stage: string | null;
}

/** The board as the component reads it: its state and its `work`. */
export interface WorkBoard {
  state: string;
  work: Work[];
}

export interface HomeFact {
  key: string;
  work: { text: string; href: string };
}

export interface HomeReport {
  facts: HomeFact[];
}

const object = (data: unknown): data is Record<string, unknown> =>
  typeof data === "object" && data !== null && !Array.isArray(data);

const text = (value: unknown): value is string => typeof value === "string" && value !== "";

const orNull = (value: unknown): string | null => (text(value) ? value : null);

/** The route's or the topic's value, or null when it isn't one. An entry of `work` with
 * no text `key` or `text` is left out. */
export function parseWork(data: unknown): WorkBoard | null {
  if (!object(data) || typeof data.state !== "string") return null;
  const work = Array.isArray(data.work) ? data.work : [];
  return {
    state: data.state,
    work: work.filter((one): one is Record<string, unknown> => object(one) && text(one.key) && text(one.text))
      .map((one) => ({ key: one.key as string, text: one.text as string, round: orNull(one.round),
                       column: orNull(one.column), stage: orNull(one.stage) })),
  };
}

/** The route's value while its last read gave one, else null. */
export function goodValue<V>(feed: Pick<Feed<V>, "value" | "failure" | "gone">): V | null {
  return feed.failure === null && !feed.gone ? feed.value : null;
}

/** Where one entry links: its step, its round, or the Rounds page. */
export function workHref(one: Work): string {
  if (one.round !== null && one.column !== null) {
    return `${PAGE}${addressRoute({ kind: "step", round: one.round, column: one.column, stage: one.stage })}`;
  }
  if (one.round !== null) return `${PAGE}${addressRoute({ kind: "round", round: one.round })}`;
  return PAGE;
}

/** What the component reports for the board: null with none and for a board in `state`
 * `error`, else a fact for each entry of `work`, in its order; a second entry for a key
 * is left out. */
export function homeFacts(board: WorkBoard | null): HomeReport | null {
  if (board === null || board.state !== "up") return null;
  const seen = new Set<string>();
  const facts: HomeFact[] = [];
  for (const one of board.work) {
    if (seen.has(one.key)) continue;
    seen.add(one.key);
    facts.push({ key: one.key, work: { text: one.text, href: workHref(one) } });
  }
  return { facts };
}
