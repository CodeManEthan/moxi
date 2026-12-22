// What sessions' `session-facts` component reports to Home, as plain data, so the Node
// tests check it directly. ui's `docs/home.md`, "Facts about another module's things", is
// the contract it fills.
//
// Every fact comes from `/api/names`: by claim, `<harness>/<session id>`, the name typed in
// the harness for each of the newest Claude Code sessions that has one. A read that failed,
// was refused or found sessions gone, and an answer that isn't the route's shape, report
// null. A name that isn't one line of text is left out, as is a second name for a claim.

import { SHAPE } from "./feed.ts";

/** The event the `session-facts` component reports to Home with. */
export const HOME_FACTS_EVENT = "moxi-home-facts";
/** How often the component reads `/api/names` while the document shows. */
export const NAMES_READ_MS = 60_000;

/** One session's typed name, by its claim. */
export interface Named {
  claim: string;
  name: string;
}

/** `/api/names`. */
export interface NamesAnswer {
  shape: number;
  now: number;
  names: Named[];
}

/** One fact Home reads: the name to show for the session the claim names. */
export interface HomeFact {
  key: string;
  name: string;
}

export interface HomeReport {
  facts: HomeFact[];
}

type Obj = Record<string, unknown>;

const isObj = (value: unknown): value is Obj =>
  typeof value === "object" && value !== null && !Array.isArray(value);
const isText = (value: unknown): value is string => typeof value === "string" && value !== "";
const isOneLine = (value: unknown): value is string =>
  typeof value === "string" && value.trim() !== "" && !/[\r\n]/.test(value);

/** `/api/names`' value, or null when it isn't one. An item that isn't a claim and a name
 * is left out. */
export function parseNames(data: unknown): NamesAnswer | null {
  if (!isObj(data) || data.shape !== SHAPE || typeof data.now !== "number" || !Array.isArray(data.names)) {
    return null;
  }
  const names = data.names.filter((item): item is Obj => isObj(item) && isText(item.claim) && typeof item.name === "string")
    .map((item) => ({ claim: item.claim as string, name: item.name as string }));
  return { shape: data.shape, now: data.now, names };
}

/** What the component reports to Home for `answer`: null when there is none, else a fact
 * for each named session in the answer's order, newest first. */
export function homeFacts(answer: NamesAnswer | null): HomeReport | null {
  if (answer === null) return null;
  const seen = new Set<string>();
  const facts: HomeFact[] = [];
  for (const { claim, name } of answer.names) {
    if (seen.has(claim) || !isOneLine(name)) continue;
    seen.add(claim);
    facts.push({ key: claim, name });
  }
  return { facts };
}
