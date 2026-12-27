// What Home's Agents row and its All agents view show, worked out with no DOM so the Node
// tests can drive it. `/api/agents` gives one row per name; this file reads that answer,
// orders it (running first, newest start first, then the rest by last start), puts the
// pinned agents first in the row and says when a pinned name the read left out needs a
// wider read, works out how many tiles fit the row, filters and searches All agents, and words each agent's
// place, state and where its settings come from, and works out New agent's choices of
// where it works (its own folder, made through `/api/new-agent`, no set place, or one of
// the projects), the lines under them and what a save came to. Every string here goes
// into the page as text.

import { boxRoute } from "./address-model.ts";
import { addressOf } from "./launch-address.ts";
import type { OffList, StartLaunch } from "./start-cost-model.ts";

/** A project preset that starts the name, and its project (null: it names none). */
export interface StartedBy {
  name: string;
  project: string | null;
}

/** One agent as `/api/agents` sends it. */
export interface Agent {
  name: string;
  /** The source its settings come from: `seat`, `preset`, `log` or `agent`. */
  settings: string;
  sources: string[];
  /** The seat preset Home's box opens on the name, or null. */
  seat: string | null;
  /** Every seat preset under the name, by preset name. */
  seats: string[];
  presets: StartedBy[];
  project_key: string | null;
  cwd: string | null;
  /** `own` (its own agent project), `project`, `folder`, or null for no place set. */
  works: string | null;
  folder_missing: boolean;
  harness: string | null;
  running: number;
  /** The newest live launch's request id. */
  open: string | null;
  /** That launch's claim, `<harness>/<session id>`, which Home's facts are keyed by. */
  session: string | null;
  last_started: string | null;
  last_request: string | null;
}

/** `/api/agents`' answer once read. */
export interface Agents {
  agents: Agent[];
  /** Every agent, the names `limit` left out included. */
  total: number;
  /** The names only the launch log knows that `limit` left out. */
  more: number;
  /** Whether projects was read. */
  projects: boolean;
  /** Which source could not be read, or "". */
  unread: string;
}

/** A fact Home hands about a session, by its claim. */
export interface Fact {
  mark?: "working" | "idle";
  words?: string;
  /** `true` when `words` say the session waits on its person. */
  yours?: true;
}

type Fields = Record<string, unknown>;

function isTable(value: unknown): value is Fields {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

const text = (value: unknown): string | null => (typeof value === "string" && value !== "" ? value : null);
const count = (value: unknown): number => (typeof value === "number" && Number.isInteger(value) && value > 0 ? value : 0);

function parseAgent(row: unknown): Agent | null {
  if (!isTable(row)) return null;
  const name = text(row.name);
  if (name === null) return null;
  const presets = Array.isArray(row.presets)
    ? row.presets.filter(isTable).flatMap((one) => {
      const preset = text(one.name);
      return preset === null ? [] : [{ name: preset, project: text(one.project) }];
    })
    : [];
  return {
    name,
    settings: text(row.settings) ?? "log",
    sources: Array.isArray(row.sources) ? row.sources.filter((one): one is string => typeof one === "string") : [],
    seat: text(row.seat),
    seats: Array.isArray(row.seats) ? row.seats.filter((one): one is string => text(one) !== null) : [],
    presets,
    project_key: text(row.project_key),
    cwd: text(row.cwd),
    works: text(row.works),
    folder_missing: row.folder_missing === true,
    harness: text(row.harness),
    running: count(row.running),
    open: text(row.open),
    session: text(row.session),
    last_started: text(row.last_started),
    last_request: text(row.last_request),
  };
}

/** `/api/agents`' value, or null when it isn't one or says the read failed. */
export function parseAgents(data: unknown): Agents | null {
  if (!isTable(data) || data.state !== "up" || !Array.isArray(data.agents)) return null;
  const agents = data.agents.map(parseAgent).filter((one): one is Agent => one !== null);
  return { agents, total: Math.max(count(data.total), agents.length), more: count(data.more),
           projects: data.projects === true, unread: text(data.unread) ?? "" };
}

function started(agent: Agent): number {
  const at = agent.last_started === null ? NaN : Date.parse(agent.last_started);
  return Number.isNaN(at) ? -Infinity : at;
}

/** The agents in the row's order: running first, newest start first, then the rest by
 * last start, a name never started last. Ties keep the server's order. */
export function ordered(agents: readonly Agent[]): Agent[] {
  return agents.map((agent, at) => ({ agent, at })).sort((one, two) => {
    const live = Number(two.agent.running > 0) - Number(one.agent.running > 0);
    if (live !== 0) return live;
    const newer = started(two.agent) - started(one.agent);
    return Number.isNaN(newer) || newer === 0 ? one.at - two.at : newer;
  }).map((one) => one.agent);
}

/** The kind of an agent's pin among the shell's pins; its key and label are the name. */
export const PIN_KIND = "agent";

/** A pin as the row reads it: its kind and key. */
export interface PinOf {
  kind: string;
  key: string;
}

/** The names of the agents pinned, in the pins' order, each once. */
export function pinnedNames(pins: readonly PinOf[]): string[] {
  return [...new Set(pins.filter((one) => one.kind === PIN_KIND).map((one) => one.key))];
}

/** The agents in the row's order: those pinned first, in the pins' order, then the rest as
 * `ordered` gives them. A pin whose agent `agents` doesn't hold is passed over; a name is
 * compared as it is written. */
export function rowOrder(agents: readonly Agent[], pins: readonly PinOf[]): Agent[] {
  const byName = new Map(agents.map((agent) => [agent.name, agent]));
  const first = pinnedNames(pins).flatMap((name) => {
    const agent = byName.get(name);
    return agent === undefined ? [] : [agent];
  });
  const taken = new Set(first);
  return [...first, ...ordered(agents).filter((agent) => !taken.has(agent))];
}

/** A read of `/api/agents` again with a wider `limit`, and the mark of the pins it is for. */
export interface WiderRead {
  limit: number;
  pins: string;
}

/** The most names one read of `/api/agents` gives: the `limit` the server takes at most,
 * its `AGENTS_MAX` in moxi_launcher's page. */
export const AGENTS_MAX = 100_000;

/** The read to make again when an agent pinned isn't in `value`, read with `limit`, while
 * names are left out (`more`): `limit` widened to take in every name left out, never past
 * `AGENTS_MAX`, for the pins' mark. Null when none is missing, none is left out, `limit` is
 * already the most, or a wider read was already asked for these pins (`asked`, the mark a
 * last one gave), so a name nobody has any more is read for once. */
export function widerRead(value: Agents, pins: readonly PinOf[], limit: number, asked: string | null): WiderRead | null {
  if (value.more <= 0 || limit >= AGENTS_MAX) return null;
  const names = pinnedNames(pins);
  const held = new Set(value.agents.map((agent) => agent.name));
  if (names.every((name) => held.has(name))) return null;
  const mark = JSON.stringify([...names].sort());
  if (mark === asked) return null;
  return { limit: Math.min(limit + value.more, AGENTS_MAX), pins: mark };
}

/** How many tiles of `tile` px, `gap` px apart, fit a row `width` px wide beside what
 * else the row holds (`rest` px, its own gap included). Never fewer than none. */
export function fitting(width: number, tile: number, gap: number, rest: number): number {
  if (!(width > 0) || !(tile > 0)) return 0;
  return Math.max(0, Math.floor((width - rest + gap) / (tile + gap)));
}

/** The link to All agents: `All 14 agents`. */
export function allLabel(total: number): string {
  return `All ${total} ${total === 1 ? "agent" : "agents"}`;
}

/** The last folder name of `path`, or the path when it has none. */
export function folderName(path: string): string {
  const parts = path.split(/[\\/]+/).filter((part) => part !== "");
  return parts.length ? parts[parts.length - 1] : path;
}

/** Where an agent works, in a few words: its own folder, its project's key, its folder's
 * last name, or `no set place`. */
export function placeWords(agent: Agent): string {
  if (agent.works === "own") return "own folder";
  if (agent.works === "project" && agent.project_key !== null) return agent.project_key;
  if (agent.works === "folder" && agent.cwd !== null) return folderName(agent.cwd);
  return "no set place";
}

/** The words Home's facts hold under the agent's name, `@<name>` (a session waiting on its
 * person, `waiting on you`), while it runs; else the words of its newest session's facts
 * when they come with `yours` (the session asks its person something); null for none. */
function namedWords(agent: Agent, facts: Readonly<Record<string, Fact>>): string | null {
  if (agent.running === 0 || agent.folder_missing) return null;
  const named = facts[`@${agent.name}`]?.words?.trim();
  if (named) return named;
  const fact = agent.session === null ? undefined : facts[agent.session];
  return fact?.yours === true ? fact.words?.trim() || null : null;
}

/** The agent's state word, as the tool boxes word its session's line: `folder missing`;
 * while it runs, the words Home's facts hold under its name (`@<name>`) first, then the
 * words its newest session's facts give with `yours`, then the word they give otherwise,
 * `running`, `2 running`; or `not running`. */
export function stateWord(agent: Agent, facts: Readonly<Record<string, Fact>>): string {
  if (agent.folder_missing) return "folder missing";
  if (agent.running === 0) return "not running";
  const fact = agent.session === null ? undefined : facts[agent.session];
  const words = namedWords(agent, facts) || fact?.words?.trim() || fact?.mark;
  if (agent.running > 1) return `${agent.running} running${words ? `, newest ${words}` : ""}`;
  return words || "running";
}

/** The mark of the agent's state while it runs: `yours` while Home's facts hold words under
 * its name, or words with `yours` for its newest session, else the mark its newest
 * session's facts give; null for none. */
export function markOf(agent: Agent, facts: Readonly<Record<string, Fact>>): "working" | "idle" | "yours" | null {
  if (agent.running === 0 || agent.folder_missing) return null;
  if (namedWords(agent, facts) !== null) return "yours";
  if (agent.session === null) return null;
  return facts[agent.session]?.mark ?? null;
}

/** Where a row's settings come from, in words: the seat preset, the project preset, its
 * newest launch, or its agent project. */
export function settingsWords(agent: Agent): string {
  if (agent.settings === "seat") return `seat preset ${agent.seat ?? agent.name}`;
  if (agent.settings === "preset") {
    const first = agent.presets[0];
    return first === undefined ? "a project preset"
      : `project preset ${first.name}${first.project ? ` in ${first.project}` : ""}`;
  }
  if (agent.settings === "agent") return `agent project ${agent.project_key ?? agent.name}`;
  return "its last launch";
}

/** The seat presets under the name besides the one the box opens. */
function otherSeats(agent: Agent): string[] {
  return agent.seats.filter((seat) => seat !== agent.seat);
}

/** The lines a row with a twin carries: where its settings come from, each other seat
 * preset under the name, and each project preset that also starts the name when its
 * settings are a seat's. A row with no act, its folder gone, says where its settings come
 * from with no twin, so the reader sees what to mend. Empty for a name only one source and
 * one seat hold. */
export function twinLines(agent: Agent): string[] {
  const others = otherSeats(agent);
  if (agent.sources.length < 2 && others.length === 0 && actOf(agent) !== null) return [];
  const lines = [`settings from ${settingsWords(agent)}`];
  for (const seat of others) lines.push(`also the seat preset ${seat}`);
  if (agent.settings !== "preset") {
    for (const preset of agent.presets) {
      lines.push(preset.project ? `also a project preset in ${preset.project}` : `also the project preset ${preset.name}`);
    }
  }
  return lines;
}

/** What a press on an agent does: Open its newest launch on Home's Launches list, Start it
 * through the box on its name (a seat's name opens the seat with its preset; any other name
 * fills only the box's comms name, which `title` says), or, with its folder gone, only Edit
 * on a seat. */
export type Act =
  | { kind: "open"; hash: string }
  | { kind: "start"; route: string; title: string | null }
  | { kind: "edit"; route: string };

/** What Start on a name that is no seat's says it does. */
export const NAME_ONLY = "Opens the box with this name only: the launch takes the box's own settings.";

/** The agent's main act; null for a row that is no seat whose folder is gone, which the
 * box can neither start nor edit. */
export function actOf(agent: Agent): Act | null {
  if (agent.running > 0 && agent.open !== null) return { kind: "open", hash: addressOf(agent.open) };
  if (agent.folder_missing) return agent.seat === null ? null : editOf(agent);
  return { kind: "start", route: boxRoute("name", agent.name), title: agent.seat === null ? NAME_ONLY : null };
}

/** Edit: the box on the agent's name, whose side sheet is one press away. */
export function editOf(agent: Agent): Act {
  return { kind: "edit", route: boxRoute("name", agent.name) };
}

/** Whether the agent offers Edit beside its main act: a seat's settings open in the box,
 * whose side sheet is one press away. */
export function editable(agent: Agent): boolean {
  return agent.seat !== null;
}

/** All agents' filters. */
export type Filter = "all" | "running" | "own" | "project";
export const FILTERS: readonly { key: Filter; label: string }[] = [
  { key: "all", label: "All" }, { key: "running", label: "Running" },
  { key: "own", label: "Own folder" }, { key: "project", label: "In a project" },
];

function folded(...parts: (string | null)[]): string {
  return parts.filter((part) => part !== null).join(" ").toLowerCase();
}

/** The agents `filter` keeps whose name, place or presets hold every word of `query`, case
 * folded, in the order given. */
export function filtered(agents: readonly Agent[], filter: Filter, query: string): Agent[] {
  const words = query.toLowerCase().split(/\s+/).filter((word) => word !== "");
  return agents.filter((agent) => {
    if (filter === "running" && agent.running === 0) return false;
    if (filter === "own" && agent.works !== "own") return false;
    if (filter === "project" && agent.works !== "project") return false;
    if (!words.length) return true;
    const hay = folded(agent.name, agent.project_key, agent.cwd, agent.seat, ...agent.seats,
                       ...agent.presets.flatMap((preset) => [preset.name, preset.project]));
    return words.every((word) => hay.includes(word));
  });
}

/** What the row reports to Home: nothing while the read holds, or that it could not read
 * the agents, which Home's count line names. */
export function rowReport(read: "up" | "failed" | "pending", agents: Agents | null): Record<string, unknown> | null {
  if (read === "failed") return { parts: [{ text: "couldn't read the agents", heavy: true }], unread: true };
  if (agents !== null && agents.unread !== "") return { parts: [{ text: agents.unread }], unread: true };
  return null;
}

// --- New agent ---------------------------------------------------------------------------

/** One project New agent may put an agent in. */
export interface ProjectChoice {
  key: string;
  root: string;
}

/** The projects of `/api/places`' `listed` that New agent offers: every row but agent and
 * topic rows, by key. Null without projects. */
export function projectChoices(data: unknown): ProjectChoice[] | null {
  if (!isTable(data) || data.state !== "up" || !Array.isArray(data.listed)) return null;
  return data.listed.filter(isTable).flatMap((row) => {
    const key = text(row.key);
    const root = text(row.root);
    if (key === null || root === null || row.kind === "agent" || row.kind === "topic") return [];
    return [{ key, root }];
  }).sort((one, two) => one.key.localeCompare(two.key));
}

/** The plain words for where a new agent works. */
export function whereWords(project: string | null): string {
  return project === null
    ? "It has no folder of its own: each launch starts where the box's place says."
    : `It works in ${project}: each launch starts in that project's folder.`;
}

/** What New agent sends to `POST /api/preset`: a new seat preset under the name, with the
 * name as its comms name and its project when one is picked. */
export function newAgentBody(name: string, project: string | null, off: OffList = null): Record<string, unknown> {
  const values = { identity: name, ...(project === null ? {} : { project }),
                   ...(off === null ? {} : { start_text_off: off }) };
  return { kind: "seat", name, values };
}

/** Why New agent can't send yet, or null when it can. */
export function nameProblem(name: string, agents: readonly Agent[]): string | null {
  const trimmed = name.trim();
  if (trimmed === "") return "Give it a name.";
  if (/\s/.test(trimmed)) return "A name has no spaces.";
  const folded = trimmed.toLowerCase();
  const taken = agents.find((agent) => agent.seat !== null
    && [agent.name, agent.seat, ...agent.seats].some((one) => one.toLowerCase() === folded));
  if (taken !== undefined) return `${taken.name} already has a seat preset.`;
  return null;
}

/** Where New agent's agent works: its own folder, no set place, or one of the projects. */
export type Where = "own" | "none" | "project";

/** What `/api/agents-dir` says of an agent's own folder. `ownFolder` is whether projects
 * can make one; `path` is the agents folder; `problem` and `hint` why it can't be used now. */
export interface AgentsDir {
  ownFolder: boolean;
  path: string | null;
  exists: boolean;
  problem: string | null;
  hint: string | null;
}

/** `/api/agents-dir`'s answer; one that failed or is no answer counts as no own folder. */
export function parseAgentsDir(data: unknown): AgentsDir {
  if (!isTable(data) || data.state !== "up" || data.own_folder !== true) {
    return { ownFolder: false, path: null, exists: false, problem: null, hint: null };
  }
  return { ownFolder: true, path: text(data.path), exists: data.exists === true, problem: text(data.problem),
           hint: text(data.hint) };
}

/** Whether New agent offers `Its own folder`: projects can make one and the agents folder
 * can be used now. */
export function ownUsable(dir: AgentsDir | null): boolean {
  return dir !== null && dir.ownFolder && dir.problem === null && dir.path !== null;
}

/** The choices of where a new agent works, in order: `Its own folder`, then `In one of my
 * projects` when there is a project to pick, while its own folder can be used; else `No
 * set place` and `In one of my projects` while there is a project to pick, else none. */
export function whereChoices(dir: AgentsDir | null, choices: readonly ProjectChoice[] | null): Where[] {
  const projects = choices !== null && choices.length > 0;
  if (ownUsable(dir)) return projects ? ["own", "project"] : ["own"];
  return projects ? ["none", "project"] : [];
}

/** The choice picked when the form has read both answers. */
export function firstWhere(dir: AgentsDir | null): Where {
  return ownUsable(dir) ? "own" : "none";
}

/** Each choice's label. */
export const WHERE_LABELS: Readonly<Record<Where, string>> = {
  own: "Its own folder", none: "No set place", project: "In one of my projects",
};

/** The plain words for where a new agent works, by the choice picked. */
export function whereLine(where: Where, project: string | null, dir: AgentsDir | null): string {
  if (where === "own" && dir !== null && dir.path !== null) {
    return dir.exists
      ? `Moxi makes a folder with its name in ${dir.path}, and each launch starts there.`
      : `Moxi makes ${dir.path} and in it a folder with its name, and each launch starts there.`;
  }
  return whereWords(where === "project" ? project : null);
}

/** The line under the choices while projects can make an agent's own folder and the agents
 * folder can't be used now: the problem, then the hint; null otherwise. */
export function folderProblem(dir: AgentsDir | null): string | null {
  if (dir === null || !dir.ownFolder || dir.problem === null) return null;
  return [dir.problem, dir.hint].filter((part) => part).join(" ");
}

/** Counts a provisional launch with a valid stand-in until the typed name can name a preset. */
export function newAgentStart(name: string, where: Where, project: string | null): { launch: StartLaunch; newName: boolean } {
  const trimmed = name.trim();
  const newName = !/^[A-Za-z0-9][A-Za-z0-9._-]*$/.test(trimmed);
  const identity = newName ? "new-agent" : trimmed;
  const values = { identity, ...(where === "project" && project !== null ? { project } : {}) };
  return { launch: { launch: { values }, own_folder: where === "own" }, newName };
}

/** Where New agent posts, and what: its own folder to `api/new-agent`, every other choice a
 * seat preset to `api/preset`. */
export function newAgentPost(name: string, where: Where, project: string | null, off: OffList): { route: string; body: Record<string, unknown> } {
  if (where === "own") {
    return { route: "api/new-agent", body: { name, ...(off === null ? {} : { start_text_off: off }) } };
  }
  return { route: "api/preset", body: newAgentBody(name, where === "project" ? project : null, off) };
}

/** What a press on Save came to, from the status and answer of `/api/new-agent` or
 * `/api/preset`: saved, with the status's words; refused, with the alert's; no answer from
 * `/api/new-agent`, when it isn't known whether the agent was saved; or a failed
 * `/api/preset`, which saved nothing. */
export type NewAgentOutcome =
  | { kind: "saved"; words: string }
  | { kind: "refused"; words: string }
  | { kind: "unknown"; words: string }
  | { kind: "failed"; words: string };

function texts(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((one): one is string => text(one) !== null) : [];
}

/** What `/api/new-agent` answered `status` and `data` for the agent `name`. */
export function newAgentOutcome(name: string, status: number, data: unknown): NewAgentOutcome {
  if (status !== 200 || !isTable(data)) {
    return { kind: "unknown", words: `Moxi didn't answer, so it isn't known whether ${name} was saved. Look in All agents before you try again.` };
  }
  if (isTable(data.refused)) {
    const words = [text(data.refused.problem), text(data.refused.hint), ...texts(data.left)].filter((part) => part !== null);
    return { kind: "refused", words: words.join(" ") || "The agent was not saved." };
  }
  const path = text(data.path) ?? "";
  return { kind: "saved", words: [`Saved ${name}. Its folder is ${path}. Start it from its tile.`, ...texts(data.warnings)].join(" ") };
}

/** What `/api/preset` answered `status` and `data` for New agent's seat preset `name`. */
export function presetOutcome(name: string, status: number, data: unknown): NewAgentOutcome {
  if (status !== 200 || !isTable(data)) return { kind: "failed", words: "The agent was not saved. Try again." };
  if (isTable(data.refused)) {
    const words = [text(data.refused.problem), text(data.refused.hint)].filter((part) => part !== null);
    return { kind: "refused", words: words.join(": ") || "The agent was not saved." };
  }
  return { kind: "saved", words: `Saved ${name}. Start it from its tile.` };
}

/** The words of `outcome` for the status line, once the form that saved `name` is closed:
 * the agent's name is in them. */
export function lateWords(name: string, outcome: NewAgentOutcome): string {
  if (outcome.kind === "refused") return `${name} was not saved. ${outcome.words}`;
  if (outcome.kind === "failed") return `${name} was not saved. Try again.`;
  return outcome.words;
}

/** New agent's box that pins the agent once it is saved. */
export const PIN_IT = "Pin it to Home";

/** The status line once the pin of an agent saved with `saved` was refused or not answered
 * (`text`, as `pin` gives it): the agent is saved all the same. */
export function pinFailedWords(saved: string, text: string): string {
  return `${saved} ${text}`;
}

/** The form's line while its save of `name` is out. */
export function savingWords(name: string): string {
  return `Still saving ${name}. Cancel closes this form, and the save goes on.`;
}

/** `answer`'s value, or null when it fails or once `limitMs` has passed; a value that comes
 * later is dropped. */
export function bounded<T>(answer: Promise<T>, limitMs: number): Promise<T | null> {
  return new Promise((resolve) => {
    const timer = setTimeout(() => resolve(null), limitMs);
    answer.then((value) => {
      clearTimeout(timer);
      resolve(value);
    }, () => {
      clearTimeout(timer);
      resolve(null);
    });
  });
}

/** A helper, a child preset, at All agents' foot. */
export interface Helper {
  name: string;
  attachments: number;
}

/** The helpers `/api/presets` lists, by name; empty when there are none or it failed. */
export function helpersOf(data: unknown): Helper[] {
  if (!isTable(data) || !Array.isArray(data.children)) return [];
  return data.children.filter(isTable).flatMap((row) => {
    const name = text(row.name);
    return name === null ? [] : [{ name, attachments: count(row.attachments) }];
  }).sort((one, two) => one.name.localeCompare(two.name));
}
