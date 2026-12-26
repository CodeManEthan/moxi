// The address that opens Home's All agents view, whole or filtered to one project, and the
// rule for which agents work in a project, worked out with no DOM so the Node tests can
// drive both. `#agents` opens All agents; `#agents?project=<key>` opens it filtered to
// that project.

import type { Agent } from "./agents-model.ts";

/** The hash that opens All agents unfiltered. */
export const ALL_ADDRESS = "#agents";
const QUERY_PREFIX = "#agents?";

/** What a hash asks of All agents: open, and the project key to filter to (null for all). */
export interface AgentsAddress {
  project: string | null;
}

/** The hash that opens All agents, filtered to `project` when given. */
export function agentsAddress(project: string | null = null): string {
  if (project === null || project === "") return ALL_ADDRESS;
  return `${QUERY_PREFIX}project=${encodeURIComponent(project)}`;
}

/** The All agents address `hash` names, or null when `hash` names something else. */
export function parseAgentsAddress(hash: string): AgentsAddress | null {
  if (hash === ALL_ADDRESS) return { project: null };
  if (!hash.startsWith(QUERY_PREFIX)) return null;
  const raw = new URLSearchParams(hash.slice(QUERY_PREFIX.length)).get("project");
  return { project: raw !== null && raw !== "" ? raw : null };
}

/** Whether `agent` works in the project `key` (ignoring case): its primary place is that
 * project, or a project preset in that project starts it. */
export function worksInProject(agent: Pick<Agent, "project_key" | "presets">, key: string): boolean {
  if (key === "") return false;
  const folded = key.toLowerCase();
  if (agent.project_key !== null && agent.project_key.toLowerCase() === folded) return true;
  return agent.presets.some((preset) => preset.project !== null && preset.project.toLowerCase() === folded);
}
