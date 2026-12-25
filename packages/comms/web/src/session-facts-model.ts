// What comms' facts for Home say, worked out with no DOM so the Node tests can read it:
// from `/api/mail-state`'s asks to the operator, one fact per name whose ask waits for the
// operator's reply, keyed `@<name>` (the name a session was started by, as comms spells
// it), with the words `waiting on you`. Whoever keeps an ask's questions, its asker waits
// all the same; the facts count nothing. A fact holds a name and its state's words, never what the
// ask says.

import type { Owed } from "./mail-model.ts";

/** The event the component reports in. */
export const HOME_FACTS_EVENT = "moxi-home-facts";
/** What a name's key starts with. */
export const NAME_MARK = "@";
/** A waiting asker's state, in words. */
export const WAITING_WORDS = "waiting on you";

export interface Fact {
  key: string;
  words: string;
}

/** The facts report's `detail`. */
export interface FactsReport {
  facts: Fact[];
}

/** The report for `owed`, the asks that wait on the operator: one fact per asker, in name
 * order; `{facts: []}` with none, and null before a read. */
export function sessionFacts(owed: readonly Owed[] | null): FactsReport | null {
  if (owed === null) return null;
  const names = [...new Set(owed.map((one) => one.author))].sort();
  return { facts: names.map((name) => ({ key: `${NAME_MARK}${name}`, words: WAITING_WORDS })) };
}
