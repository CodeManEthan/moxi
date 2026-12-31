// Offers' model, with no DOM so the Node tests can drive it: what the answering server
// offers, by module, and, with comms installed, the names of the connector's own that its
// sign-ins send under, as comms' roster lists them.
//
// Offers shows while the server answers and serves a tool. A sign-in with no identity acts
// as comms' own default, which the page names only from the identity a call it has read
// logged.

import type { Calls } from "./today.ts";
import type { Signins } from "./signins.ts";
import type { Door, Tool } from "./words.ts";

/** Whether Offers shows: the server answers and serves a tool. */
export function offered(door: Door | null): boolean {
  return door !== null && door.state === "up" && door.elsewhere === null && door.server === "answers"
    && door.tools !== null && door.tools.length > 0;
}

/** A module and the tools it serves, in the server's order. */
export interface ModuleTools {
  module: string;
  tools: { name: string; title: string | null }[];
}

/** The tools by module, each module where its first tool stands. */
export function byModule(tools: readonly Tool[]): ModuleTools[] {
  const out = new Map<string, ModuleTools>();
  for (const tool of tools) {
    const module = tool.provider;
    let group = out.get(module);
    if (group === undefined) {
      group = { module, tools: [] };
      out.set(module, group);
    }
    group.tools.push({ name: tool.name, title: tool.title });
  }
  return [...out.values()];
}

/** The closed line: `<n> tools from <k> modules`. */
export function closedLine(door: Door): string {
  const tools = door.tools ?? [];
  const modules = byModule(tools).length;
  const n = tools.length === 1 ? "1 tool" : `${tools.length} tools`;
  return `${n} from ${modules === 1 ? "1 module" : `${modules} modules`}`;
}

export const OWN_NAME = "Messages go out under a name of the connector's own, never yours.";
export const ROSTER_UNREADABLE = "Comms' list of agents can't be read, so the names the connector sends under "
  + "aren't shown.";

/** The names the live sign-ins act as: each one's own identity, and for one that names none
 * the identity its calls logged, from the lists read. */
export function identities(signins: Signins | null, lists: readonly (Calls | null)[]): string[] {
  if (signins === null) return [];
  const out = new Set<string>();
  const without = new Set<string>();
  for (const row of signins.live) {
    if (row.identity !== null) out.add(row.identity);
    else without.add(row.id);
  }
  for (const list of lists) {
    for (const call of list?.calls ?? []) {
      if (call.grant !== null && without.has(call.grant) && call.fields.identity !== undefined) {
        out.add(call.fields.identity);
      }
    }
  }
  return [...out].sort();
}

/** The names on comms' roster, from `/api/roster`' data; null when it can't be read. */
export function parseRosterNames(data: unknown): Set<string> | null {
  if (typeof data !== "object" || data === null || Array.isArray(data)) return null;
  const d = data as Record<string, unknown>;
  if (d.state !== "up" || !Array.isArray(d.rows)) return null;
  const names = new Set<string>();
  for (const row of d.rows) {
    if (typeof row === "object" && row !== null && typeof (row as Record<string, unknown>).qualified === "string") {
      names.add((row as Record<string, string>).qualified);
    }
  }
  return names;
}

/** Comms' roster, as Offers needs it: the names it lists. */
export interface Roster {
  state: "up" | "error";
  detail: string | null;
  names: Set<string>;
}

/** Comms' roster from `/api/roster`' data; null when it can't be read. An `offline` answer
 * is one that can't be read: it says nothing of who is on the roster. */
export function parseRoster(data: unknown): Roster | null {
  const names = parseRosterNames(data);
  return names === null ? null : { state: "up", detail: null, names };
}

/** `<name> on Comms` for each name the sign-ins act as that comms' roster lists; each
 * opens `agent/<name>` on comms' page. */
export function onComms(names: readonly string[], roster: ReadonlySet<string>): { name: string; text: string;
                                                                                     route: string }[] {
  return names.filter((name) => roster.has(name)).map((name) => ({ name, text: `${name} on Comms`,
                                                                   route: `agent/${name}` }));
}
