// What the launcher's `launch-names` and `session-titles` components report to Home,
// as plain data. ui's `docs/home.md`, "Facts about another module's things", is their contract.
//
// Every fact comes from `/api/running`: by claim, `<harness>/<session id>`, the comms
// identity or recorded name of each running launch, or the title the user gave it.
// A launch gives none when it has no such name, when the launcher hasn't learned its
// session, or when another running launch holds the same session, since Home could not tell
// whose name it is. A read that failed or was refused, and an answer in another `state`
// than `up`, report null.

import { claimOf, knowsSession, withoutStamp } from "./running-model.ts";
import type { Running, RunningEntry } from "./running-model.ts";

/** The event the component reports to Home with. */
export const HOME_FACTS_EVENT = "moxi-home-facts";
/** How often the component reads `/api/running` while the document shows. */
export const READ_MS = 30_000;

/** One fact Home reads: the name to show for the session the claim names. */
export interface NameFact {
  key: string;
  name: string;
}

export interface NamesReport {
  facts: NameFact[];
}

/** The name `entry` was given, "" for none. */
function givenName(entry: RunningEntry): string {
  return entry.identity || (entry.has_recorded_name ? withoutStamp(entry.name) : "");
}

/** What the component reports to Home for `running`: null when there is none to read, else
 * a fact for each running launch that has a name and its session to itself, in the
 * answer's order. */
export function launchNames(running: Running | null): NamesReport | null {
  return namesFor(running, givenName);
}

/** The titles of running launches that know and hold their session alone. */
export function sessionTitles(running: Running | null): NamesReport | null {
  return namesFor(running, (entry) => entry.title ?? "");
}

function namesFor(running: Running | null, nameOf: (entry: RunningEntry) => string): NamesReport | null {
  if (running === null || running.state !== "up") return null;
  const held = new Map<string, number>();
  for (const entry of running.sessions) held.set(claimOf(entry), (held.get(claimOf(entry)) ?? 0) + 1);
  const facts = running.sessions
    .filter((entry) => knowsSession(entry) && held.get(claimOf(entry)) === 1)
    .map((entry) => ({ key: claimOf(entry), name: nameOf(entry) }))
    .filter((fact) => fact.name !== "");
  return { facts };
}
