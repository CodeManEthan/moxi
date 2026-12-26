// What the launcher's `launch-names` component reports to Home, as plain data, so the Node
// tests check it directly. ui's `docs/home.md`, "Facts about another module's things", is
// the contract it fills.
//
// Every fact comes from `/api/running`: by claim, `<harness>/<session id>`, the name each
// running launch has of its own (`ownName`), which is the one the launcher's own rows draw.
// A launch gives none when it has no such name, when the launcher hasn't learned its
// session, or when another running launch holds the same session, since Home could not tell
// whose name it is. A read that failed or was refused, and an answer in another `state`
// than `up`, report null.

import { claimOf, knowsSession, namingOf, ownName } from "./running-model.ts";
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

/** The end of the name the launcher gives a launch without one, in the 12-hour clock
 * (`moxi 4:13 PM`), which `ownName` takes for a name of the launch's own. */
const TWELVE_HOUR = /^\d{1,2}:\d{2} [AP]M$/;

/** The name `entry` was given, "" for none. */
function givenName(entry: RunningEntry): string {
  const naming = namingOf(entry);
  const lead = `${naming.folder} `;
  if (!naming.identity && naming.name.startsWith(lead) && TWELVE_HOUR.test(naming.name.slice(lead.length))) return "";
  return ownName(naming);
}

/** What the component reports to Home for `running`: null when there is none to read, else
 * a fact for each running launch that has a name and its session to itself, in the
 * answer's order. */
export function launchNames(running: Running | null): NamesReport | null {
  if (running === null || running.state !== "up") return null;
  const held = new Map<string, number>();
  for (const entry of running.sessions) held.set(claimOf(entry), (held.get(claimOf(entry)) ?? 0) + 1);
  const facts = running.sessions
    .filter((entry) => knowsSession(entry) && held.get(claimOf(entry)) === 1)
    .map((entry) => ({ key: claimOf(entry), name: givenName(entry) }))
    .filter((fact) => fact.name !== "");
  return { facts };
}
