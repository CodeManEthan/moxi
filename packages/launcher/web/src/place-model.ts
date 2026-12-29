// The place menu of the line above Home's box, worked out with no DOM so the Node tests can
// drive it. prompt.ts draws it.
//
// The menu sorts every place a launch can start in into tabs by kind, in this order:
// One-offs (`Scratch`, `+ New inbox folder` and the kept inbox folders with notes, the
// folders launched in that are no project's, and a typed folder path), Projects (projects
// rows of every kind but `agent` and `topic`), Topics (rows of kind `topic`, while notes is
// there to declare the kind) and Agents (rows of kind `agent`, an agent's home folder; a
// seat is a preset, never a row, so none is listed here). Without projects only One-offs is
// left, and the menu draws no tabs. Each tab's rows are those launched in first, newest
// first, then the rest by key; the kept inbox folders go newest changed first.
//
// Typing searches the open tab by key, root, folder or slug, case folded; each tab's label
// counts what matches, and a search with no match on the open tab names the tabs that have
// one.
//
// Every string here goes into the page as text.

import type { TimeAt, Times } from "/m/ui/client.js";

import {
  folderFace, INBOX_DIM, kindWord, pickOf, placeTime, ROW_MAX, samePick, SCRATCH, SCRATCH_SAYS, tilde,
  typedFolder,
} from "./prompt-model.ts";
import type { InboxOne, Listed, Pick, Place } from "./prompt-model.ts";
import { nameHolders, runningWords } from "./preset-model.ts";
import { AGENTS_UNREAD, ordered, placeWords } from "./agents-model.ts";
import type { Agent, Agents } from "./agents-model.ts";
import type { PresetProblem } from "./panel.ts";
import type { RunningEntry } from "./running-model.ts";

/** A tab of the menu. */
export type Tab = "oneoff" | "project" | "topic" | "agent";

/** The tabs, in their order. */
export const TABS: readonly Tab[] = ["oneoff", "project", "topic", "agent"];

/** Each tab's label. */
export const TAB_WORDS: Readonly<Record<Tab, string>> = {
  oneoff: "One-offs", project: "Projects", topic: "Topics", agent: "Agents",
};

/** The menu's title on a narrow page, where it fills the screen. */
export const MENU_TITLE = "Where this launch goes";

/** Each tab's find field. */
export const FIND_WORDS: Readonly<Record<Tab, string>> = {
  oneoff: "Find an inbox folder, or type a folder path",
  project: "Find a project",
  topic: "Find a topic",
  agent: "Find an agent's home",
};

/** The line a tab with no row draws, where one is drawn: how to add one. */
export const EMPTY_WORDS: Readonly<Partial<Record<Tab, string>>> = {
  topic: "No topics yet. moxi projects add KEY --kind topic --create makes one.",
  agent: "No agent homes yet. moxi projects add KEY --kind agent adds one.",
  project: "No projects yet. moxi projects add KEY adds one.",
};

/** How `/api/places`' `unread` starts when the projects rows could not be read. */
export const PROJECTS_UNREAD = "projects can't be read";

/** The line an empty tab draws with no search, or undefined: none while the tab has rows or a
 * search is typed, and none on a tab of projects rows while those could not be read, where
 * the read failure is the whole story. */
export function emptyLine(tab: Tab, rows: number, query: string, unread: string): string | undefined {
  if (rows > 0 || query.trim() !== "") return undefined;
  if (tab !== "oneoff" && unread.startsWith(PROJECTS_UNREAD)) return undefined;
  return EMPTY_WORDS[tab];
}

/** The `+ New inbox folder` row, what a scratch folder is in the menu, and a typed folder. */
export const NEW_INBOX_ROW = "+ New inbox folder";
export const TYPED_SAYS = "a folder, as typed";

/** What the menu has to sort: the places launched in, the projects rows (null without
 * projects), the kept inbox folders (null without notes), the launches running now, and
 * whether the form takes a scratch folder and a new inbox folder. */
export interface MenuFacts {
  places: readonly Place[];
  listed: readonly Listed[] | null;
  inbox: readonly InboxOne[] | null;
  running: readonly RunningEntry[];
  scratch: boolean;
  newInbox: boolean;
  /** The slug a new inbox folder takes now. */
  slug: string;
  home: string;
}

/** One row of the menu. `id` is unique in the menu; `name`, after the dim part, is what the
 * row is; `detail` says where it is; `time` when it was last launched in, or last changed
 * for an inbox folder; `holder` is the newest launch running now under an agent home's key. */
export interface MenuRow {
  id: string;
  tab: Tab;
  pick: Pick;
  dim: string;
  name: string;
  detail: string;
  time: string;
  current: boolean;
  holder: RunningEntry | null;
  /** What a search reads, case folded. */
  hay: string;
}

/** The tab a projects row of `kind` sits in. */
export function tabOf(kind: string): Tab {
  return kind === "agent" ? "agent" : kind === "topic" ? "topic" : "project";
}

/** The tabs drawn: One-offs always; Projects and Agents with projects; Topics with projects
 * while notes is there (its answer lists the inbox) or a row of kind `topic` is listed. */
export function tabsShown(listed: readonly Listed[] | null, inbox: readonly InboxOne[] | null): Tab[] {
  if (listed === null) return ["oneoff"];
  const topics = inbox !== null || listed.some((row) => row.kind === "topic");
  return TABS.filter((tab) => tab !== "topic" || topics);
}

/** The tab the menu opens on: the tab of the place picked now. */
export function tabOfPick(pick: Pick, listed: readonly Listed[] | null, shown: readonly Tab[]): Tab {
  let tab: Tab = "oneoff";
  if (pick.kind === "project") tab = tabOf(listed?.find((row) => row.key === pick.key)?.kind ?? "");
  else if (pick.kind === "choose") tab = "project";
  return shown.includes(tab) ? tab : "oneoff";
}

function folded(...parts: string[]): string {
  return parts.join(" ").toLowerCase();
}

/** The newest launch time of each project key, and of each folder no project holds, as
 * the places list them (newest first). */
function launchedAt(places: readonly Place[], projects: boolean, home: string): Map<string, string> {
  const at = new Map<string, string>();
  for (const place of places) {
    const pick = pickOf(place, projects);
    const key = pick.kind === "project" ? `project ${pick.key}` : `folder ${tilde(place.cwd, home)}`;
    if (!at.has(key)) at.set(key, place.at);
  }
  return at;
}

/** Every row of every tab, before a search: each tab's rows in its order. */
export function menuRows(facts: MenuFacts, pick: Pick, times: Times, now: TimeAt): MenuRow[] {
  const { home } = facts;
  const projects = facts.listed !== null;
  const at = launchedAt(facts.places, projects, home);
  const out: MenuRow[] = [];
  const row = (fields: Omit<MenuRow, "current" | "holder"> & { holder?: RunningEntry | null }): void => {
    out.push({ holder: null, ...fields, current: samePick(fields.pick, pick, home) });
  };
  if (facts.scratch) {
    row({ id: "scratch", tab: "oneoff", pick: { kind: "scratch" }, dim: "", name: SCRATCH, detail: SCRATCH_SAYS, time: "",
          hay: folded(SCRATCH, SCRATCH_SAYS) });
  }
  if (facts.newInbox && facts.inbox !== null) {
    row({ id: "new-inbox", tab: "oneoff", pick: { kind: "inbox" }, dim: "", name: NEW_INBOX_ROW,
          detail: newInboxWords(facts.slug), time: "", hay: folded(NEW_INBOX_ROW, "inbox") });
  }
  const kept = new Set<string>();
  const inbox = [...(facts.inbox ?? [])].sort((a, b) => (a.modified < b.modified ? 1 : a.modified > b.modified ? -1
    : a.slug < b.slug ? -1 : 1));
  for (const one of inbox) {
    kept.add(tilde(one.path, home));
    row({ id: `inbox:${one.slug}`, tab: "oneoff", pick: { kind: "folder", path: one.path }, dim: INBOX_DIM, name: one.slug,
          detail: "", time: placeTime(one.modified, times, now), hay: folded(`${INBOX_DIM}${one.slug}`, one.path) });
  }
  for (const place of facts.places) {
    const mine = pickOf(place, projects);
    const shown = tilde(place.cwd, home);
    if (mine.kind !== "folder" || kept.has(shown) || out.some((one) => one.id === `folder:${shown}`)) continue;
    const face = folderFace(place.cwd, home, ROW_MAX);
    row({ id: `folder:${shown}`, tab: "oneoff", pick: mine, ...face, detail: "",
          time: placeTime(place.at, times, now), hay: folded(shown, place.cwd) });
  }
  const listed = [...(facts.listed ?? [])].sort((a, b) => {
    const left = at.get(`project ${a.key}`) ?? "";
    const right = at.get(`project ${b.key}`) ?? "";
    if (left !== right) return left < right ? 1 : -1;
    return a.key < b.key ? -1 : a.key > b.key ? 1 : 0;
  });
  for (const one of listed) {
    const tab = tabOf(one.kind);
    const holder = tab === "agent" ? nameHolders(one.key, facts.running)[0] ?? null : null;
    row({ id: `key:${one.key}`, tab, pick: { kind: "project", key: one.key }, dim: "", name: one.key,
          detail: tilde(one.root, home), time: placeTime(at.get(`project ${one.key}`) ?? "", times, now), holder,
          hay: folded(one.key, tilde(one.root, home), one.root) });
  }
  return out;
}

/** What `+ New inbox folder` says it makes. */
export function newInboxWords(slug: string): string {
  return `notes makes ${INBOX_DIM}${slug} at launch`;
}

/** The word the line under the box starts with for a new inbox folder. */
export const INBOX_WORD = "Inbox";

/** The line under the box for the place picked, where it has one: `word`, the row's
 * `name` in bold (none for a new inbox folder), what `said`, and the launch `holder`
 * that `Open` goes to. */
export interface PlaceLine {
  word: string;
  name: string;
  said: string;
  holder: RunningEntry | null;
}

/**
 * The line under the box for `pick`: for a new inbox folder, `Inbox · notes makes
 * inbox/<slug> at launch`, following the box as the slug does; for an agent home a launch
 * running now holds by its key, `Agent <key> · running in slot 3 · Open`, read by the same
 * name match as the Seat palette, the button staying a launch. Null for any other place.
 */
export function placeLine(pick: Pick, listed: readonly Listed[] | null, running: readonly RunningEntry[],
                          slug: string): PlaceLine | null {
  if (pick.kind === "inbox") return { word: INBOX_WORD, name: "", said: newInboxWords(slug), holder: null };
  if (pick.kind !== "project" || listed?.find((row) => row.key === pick.key)?.kind !== "agent") return null;
  const holder = nameHolders(pick.key, running)[0] ?? null;
  return holder === null ? null : { word: kindWord("agent"), name: pick.key, said: runningWords(holder), holder };
}

/** The row a typed folder path offers on One-offs, or null when `query` is not a path. */
export function typedRow(query: string, pick: Pick, home: string): MenuRow | null {
  const path = typedFolder(query);
  if (path === null) return null;
  const mine: Pick = { kind: "folder", path };
  return { id: `typed:${path}`, tab: "oneoff", pick: mine, ...folderFace(path, home, ROW_MAX), detail: TYPED_SAYS,
           time: "", current: samePick(mine, pick, home), holder: null, hay: path.toLowerCase() };
}

/** Whether a row matches a search: every row for an empty one, else a row whose key, root,
 * folder or slug holds it, case folded. */
export function matches(row: MenuRow, query: string): boolean {
  const said = query.trim().toLowerCase();
  return said === "" || row.hay.includes(said);
}

/** The rows a tab shows for `query`: its rows that match, a typed path first on One-offs. */
export function tabRows(rows: readonly MenuRow[], tab: Tab, query: string, pick: Pick, home: string): MenuRow[] {
  const typed = tab === "oneoff" ? typedRow(query, pick, home) : null;
  const found = rows.filter((row) => row.tab === tab && matches(row, query));
  return typed === null ? found : [typed, ...found];
}

/** How many rows each shown tab has for `query`. */
export function tabCounts(rows: readonly MenuRow[], shown: readonly Tab[], query: string, pick: Pick,
                          home: string): Record<Tab, number> {
  const out = { oneoff: 0, project: 0, topic: 0, agent: 0 };
  for (const tab of shown) out[tab] = tabRows(rows, tab, query, pick, home).length;
  return out;
}

/** The tab `step` tabs on from `tab` among those shown, round the ends. */
export function nextTab(tab: Tab, shown: readonly Tab[], step: number): Tab {
  const at = Math.max(0, shown.indexOf(tab));
  return shown[(at + step + shown.length * 2) % shown.length];
}

/** A search with no match on the open tab: what it says, and the other tabs that have
 * matches with how many each, in order. */
export interface Miss {
  said: string;
  others: { tab: Tab; count: number }[];
}

/** The miss line for `query` on `tab`, or null when the tab has a match or nothing is typed. */
export function missLine(tab: Tab, counts: Readonly<Record<Tab, number>>, shown: readonly Tab[],
                         query: string): Miss | null {
  const said = query.trim();
  if (said === "" || counts[tab] > 0) return null;
  const others = shown.filter((other) => other !== tab && counts[other] > 0)
    .map((other) => ({ tab: other, count: counts[other] }));
  if (others.length === 0) {
    return { said: `Nothing matches “${said}”. Type a folder path, starting with ~ or /, to start in that folder.`,
             others };
  }
  return { said: `No ${TAB_WORDS[tab].toLowerCase()} match “${said}”.`, others };
}

/** A tab's count while nothing is typed, as its find field says it: `4 projects`; with a
 * search, `1 of 4`. */
export function countWords(tab: Tab, shown: number, total: number, query: string): string {
  return query.trim() === "" ? `${total} ${TAB_WORDS[tab].toLowerCase()}` : `${shown} of ${total}`;
}

// --- a new inbox folder's slug ---------------------------------------------------------------

/** notes' slug rule: a lower-case letter or digit, then up to 62 more of letters, digits and
 * `-`. A slug that breaks it is refused at preview with notes' own sentence. */
export const INBOX_SLUG = /^[a-z0-9][a-z0-9-]{0,62}$/;
/** The longest slug notes takes, in characters. */
export const SLUG_MAX_CHARS = 63;

/** A day as a slug starts with it: `2026-11-26`, in the shown zone. */
export function slugDate(times: Times, at: TimeAt): string {
  return times.day(at);
}

/**
 * The slug a new inbox folder takes: `date`, then the brief's first three words, lower-cased,
 * a letter's accents dropped and each run of other characters made one `-`, cut to notes'
 * longest slug. An empty brief gives the date alone. A slug `taken` already holds takes
 * `-2`, `-3` and on.
 */
export function inboxSlug(brief: string, date: string, taken: Iterable<string> = []): string {
  const words = brief.normalize("NFKD").replace(/[̀-ͯ]/g, "").toLowerCase().match(/[a-z0-9]+/g) ?? [];
  const base = [date, ...words.slice(0, 3)].join("-");
  const held = new Set(taken);
  const cut = (text: string, room: number) => text.slice(0, room).replace(/-+$/, "");
  let slug = cut(base, SLUG_MAX_CHARS);
  for (let n = 2; held.has(slug); n += 1) slug = `${cut(base, SLUG_MAX_CHARS - `-${n}`.length)}-${n}`;
  return slug;
}

// --- the one menu: groups by kind, agents first -----------------------------------------------

/** A group of the one menu, by what its rows are. */
export type Group = "agent" | "project" | "topic" | "inbox" | "neither";

/** The groups, in their order. */
export const GROUPS: readonly Group[] = ["agent", "project", "topic", "inbox", "neither"];

/** Each group's heading. */
export const GROUP_WORDS: Readonly<Record<Group, string>> = {
  agent: "Agents", project: "Projects", topic: "Topics", inbox: "Inbox", neither: "Neither",
};

/** How many names Agents shows before its `more` row, and how many rows each other group. */
export const AGENT_CUT = 4;
export const PLACE_CUT = 3;

/** The one menu's find field, and what it says once `Another folder` is pressed. */
export const FIND_ONE = "Find an agent or a place, or type a folder path";
export const TYPE_PATH = "Type a folder path";

/** The rows of the one menu that are no place: the new inbox folder, another folder, the
 * link to All agents at the foot of Agents. */
export const NEW_INBOX_ONE = "New inbox folder";
export const ANOTHER_FOLDER = "Another folder";
export const OLDER_AGENTS = "Older ones are in All agents";

/** The words of a row that can't be picked, and of one whose preset has an error. */
export const FOLDER_MISSING = "folder missing";
export const NEEDS_FIX = "needs a fix";

/** What a group's `more` row says: `10 more agents`, `6 more projects`. */
export function moreWords(group: Group, count: number): string {
  const noun = { agent: "agents", project: "projects", topic: "topics", inbox: "inbox folders", neither: "folders" }[group];
  return `${count} more ${noun}`;
}

/** The line a search with no match at all draws. */
export function nothingMatches(query: string): string {
  return `Nothing matches “${query.trim()}”. Type a folder path to start in that folder.`;
}

/** What a pick of an agent's row puts into the box. `seat` that seat and its place; `preset`
 * that project preset and its place, under `name` as the comms name; `own` the agent's own
 * folder, a projects row of kind `agent`, with the name; `again` the newest launch under the
 * name that can run again; `name` the name alone. */
export type AgentPick =
  | { kind: "seat"; seat: string; name: string }
  | { kind: "preset"; preset: string; name: string }
  | { kind: "own"; key: string; name: string }
  | { kind: "again"; request: string; name: string }
  | { kind: "name"; name: string };

/** What the box has on now that names an agent: the seat or project preset applied, and the
 * comms name it fills; each null for none. */
export interface AgentOn {
  seat: string | null;
  preset: string | null;
  name: string | null;
}

export const NO_AGENT_ON: AgentOn = { seat: null, preset: null, name: null };

/** What the one menu sorts beside the places: `/api/agents`' answer (null without one or
 * when it failed: `agentsRead` says which), the presets' problems, and what the box names. */
export interface OneFacts extends MenuFacts {
  agents: Agents | null;
  /** Whether `/api/agents` was asked and failed. */
  agentsFailed: boolean;
  problems: readonly PresetProblem[];
  on: AgentOn;
  /** `/api/places`' `unread`, or "". */
  unread: string;
}

/** One row of the one menu. `who` is the agent's name a row stands under (the cut counts
 * names, never rows), "" for a place; `which` says which of a name's presets the row is;
 * `note` is `needs a fix` or `folder missing`; `off` rows can't be picked; `running` says a
 * launch runs under the name, `holder` the newest of this launcher's that does, `open` that
 * launch's request id as `/api/agents` gives it. */
export interface OneRow {
  id: string;
  group: Group;
  pick: Pick | null;
  agent: AgentPick | null;
  who: string;
  which: string;
  dim: string;
  name: string;
  detail: string;
  time: string;
  note: string;
  off: boolean;
  current: boolean;
  running: boolean;
  holder: RunningEntry | null;
  open: string | null;
  hay: string;
}

/** The groups the one menu draws: Agents with an answer that lists one, an agent folder or a
 * failed read to say so; Projects with projects; Topics as the Topics tab was; Inbox while
 * notes is there and it has a row; Neither always. */
export function groupsShown(facts: OneFacts): Group[] {
  const listed = facts.listed;
  const out: Group[] = [];
  if ((facts.agents?.agents.length ?? 0) > 0 || (facts.agents?.more ?? 0) > 0 || facts.agentsFailed
      || (listed ?? []).some((row) => row.kind === "agent")) out.push("agent");
  if (listed !== null) out.push("project");
  if (listed !== null && tabsShown(listed, facts.inbox).includes("topic")) out.push("topic");
  if (facts.inbox !== null && (facts.newInbox || facts.inbox.length > 0)) out.push("inbox");
  out.push("neither");
  return out;
}

function hasError(kind: "seat" | "project", name: string, problems: readonly PresetProblem[]): boolean {
  return problems.some((problem) => problem.where === `${kind}.${name}` && problem.level === "error");
}

/** The presets a name stands under, the one its settings come from first: its seat, its
 * other seats, then its project presets. */
function presetsUnder(agent: Agent): ({ kind: "seat"; name: string } | { kind: "project"; name: string; project: string | null })[] {
  const seats = agent.seat === null ? agent.seats : [agent.seat, ...agent.seats.filter((seat) => seat !== agent.seat)];
  return [...seats.map((name) => ({ kind: "seat" as const, name })),
          ...agent.presets.map((one) => ({ kind: "project" as const, name: one.name, project: one.project }))];
}

/** The rows of one agent: one per preset where several presets start the name, each saying
 * which (`seat preset planner-codex`, `project preset kestrel in kestrel`), else one. */
function agentRows(agent: Agent, facts: OneFacts, own: Listed | null, times: Times, now: TimeAt): OneRow[] {
  const holder = nameHolders(agent.name, facts.running)[0] ?? null;
  const running = agent.running > 0 || holder !== null;
  const detail = own !== null ? "own folder" : placeWords(agent);
  const time = running ? "" : placeTime(agent.last_started ?? "", times, now);
  const base = {
    group: "agent" as const, who: agent.name, dim: "", name: agent.name, detail, time, running, holder, open: agent.open,
    off: agent.folder_missing,
  };
  const on = facts.on;
  const presets = presetsUnder(agent);
  const hay = (...more: string[]) => folded(agent.name, detail, ...more);
  if (presets.length === 0) {
    let pick: AgentPick;
    if (own !== null) pick = { kind: "own", key: own.key, name: agent.name };
    else if (agent.again !== null) pick = { kind: "again", request: agent.again, name: agent.name };
    else pick = { kind: "name", name: agent.name };
    const current = on.seat === null && on.preset === null && on.name === agent.name;
    return [{ ...base, id: `agent:${agent.name}`, pick: own === null ? null : { kind: "project", key: own.key }, agent: pick,
              which: "", note: agent.folder_missing ? FOLDER_MISSING : "", current, hay: hay() }];
  }
  const several = presets.length > 1;
  return presets.map((preset) => {
    const which = preset.kind === "seat" ? `seat preset ${preset.name}`
      : `project preset ${preset.name}${preset.project ? ` in ${preset.project}` : ""}`;
    const pick: AgentPick = preset.kind === "seat" ? { kind: "seat", seat: preset.name, name: agent.name }
      : { kind: "preset", preset: preset.name, name: agent.name };
    const current = preset.kind === "seat" ? on.seat === preset.name
      : on.preset === preset.name && on.name === agent.name;
    const note = agent.folder_missing ? FOLDER_MISSING : hasError(preset.kind, preset.name, facts.problems) ? NEEDS_FIX : "";
    return { ...base, id: several ? `agent:${agent.name}:${preset.kind}:${preset.name}` : `agent:${agent.name}`, pick: null,
             agent: pick, which: several ? which : "", note, current, hay: hay(which) };
  });
}

function placeRow(row: MenuRow, group: Group): OneRow {
  return { id: row.id, group, pick: row.pick, agent: null, who: "", which: "", dim: row.dim, name: row.name,
           detail: row.detail, time: row.time, note: "", off: false, current: row.current, running: row.holder !== null,
           holder: row.holder, open: null, hay: row.hay };
}

/** Every row of the one menu, before a search, each group's in its order: Agents in
 * `ordered`'s order, each agent folder reached through the agent whose `project_key` it is
 * and one no agent holds after them; then Projects, Topics and Inbox as the tabs had them;
 * then Neither: Scratch and the folders launched in that are no project's. */
export function oneRows(facts: OneFacts, pick: Pick, times: Times, now: TimeAt): OneRow[] {
  const rows = menuRows(facts, pick, times, now);
  const folders = new Map((facts.listed ?? []).filter((row) => row.kind === "agent").map((row) => [row.key, row]));
  const out: OneRow[] = [];
  const held = new Set<string>();
  for (const agent of ordered(facts.agents?.agents ?? [])) {
    const own = agent.project_key === null ? null : folders.get(agent.project_key) ?? null;
    if (own !== null) held.add(own.key);
    out.push(...agentRows(agent, facts, own, times, now));
  }
  for (const row of rows) {
    if (row.tab === "agent" && !held.has(row.pick.kind === "project" ? row.pick.key : "")) {
      out.push({ ...placeRow(row, "agent"), who: row.name });
    }
  }
  for (const group of ["project", "topic"] as const) {
    for (const row of rows) if (row.tab === group) out.push(placeRow(row, group));
  }
  for (const row of rows) if (row.tab === "oneoff" && (row.id === "new-inbox" || row.id.startsWith("inbox:"))) {
    out.push({ ...placeRow(row, "inbox"), name: row.id === "new-inbox" ? NEW_INBOX_ONE : row.name });
  }
  for (const row of rows) if (row.tab === "oneoff" && (row.id === "scratch" || row.id.startsWith("folder:"))) {
    out.push(placeRow(row, "neither"));
  }
  return out;
}

/** A group as the one menu draws it: its rows, how many names or rows the cut left out
 * (0 for none, and always 0 in a search), whether Agents ends with the link to All agents,
 * the line an empty group draws and the line a failed read draws in it. */
export interface GroupView {
  group: Group;
  rows: OneRow[];
  more: number;
  older: boolean;
  empty: string;
  unread: string;
}

/** The typed path a search offers first under Neither, or null when it is not one. */
export function typedOne(query: string, pick: Pick, home: string): OneRow | null {
  const row = typedRow(query, pick, home);
  return row === null ? null : placeRow(row, "neither");
}

/**
 * The groups the one menu draws for `query`. With nothing typed each group is cut: Agents
 * after its first `AGENT_CUT` names (the rows of one name are never parted), the others
 * after `PLACE_CUT` rows, the row in force shown also past the cut, unless the group is in
 * `whole`. A search shows every match of every group, no cut, a typed path first under
 * Neither, and Neither first then; a group with no match is left out. `Another folder` is
 * the menu's to draw at Neither's foot; an empty Projects or Topics says how to add one; a
 * failed read says so in its group.
 */
export function oneGroups(rows: readonly OneRow[], facts: OneFacts, query: string, whole: ReadonlySet<Group>,
                          pick: Pick): GroupView[] {
  const searching = query.trim() !== "";
  const typed = typedOne(query, pick, facts.home);
  const shown = groupsShown(facts);
  const out: GroupView[] = [];
  for (const group of shown) {
    const mine = rows.filter((row) => row.group === group && matches({ hay: row.hay } as MenuRow, query));
    const all = group === "neither" && typed !== null ? [typed, ...mine] : mine;
    let kept = all;
    let more = 0;
    if (!searching && !whole.has(group)) {
      if (group === "agent") {
        const names = [...new Set(all.map((row) => row.who))];
        const cut = new Set(names.slice(0, AGENT_CUT));
        kept = all.filter((row) => cut.has(row.who) || row.current);
        more = names.filter((name) => !cut.has(name) && !all.some((row) => row.who === name && row.current)).length;
      } else {
        kept = all.filter((row, at) => at < PLACE_CUT || row.current);
        more = all.length - kept.length;
      }
    }
    const older = group === "agent" && (facts.agents?.more ?? 0) > 0;
    const unread = group === "agent" && facts.agentsFailed ? AGENTS_UNREAD
      : (group === "project" || group === "topic") && facts.unread.startsWith(PROJECTS_UNREAD) ? facts.unread : "";
    const empty = searching || unread !== "" || (group !== "project" && group !== "topic") ? ""
      : emptyLine(group, all.length, query, facts.unread) ?? "";
    if (searching && kept.length === 0 && !older) continue;
    out.push({ group, rows: kept, more, older, empty, unread });
  }
  if (typed !== null) {
    const at = out.findIndex((view) => view.group === "neither");
    if (at > 0) out.unshift(...out.splice(at, 1));
  }
  return out;
}

/** The line the one menu draws for a search no row of any group matches, or null. */
export function oneMiss(groups: readonly GroupView[], query: string): string | null {
  return query.trim() === "" || groups.some((view) => view.rows.length > 0) ? null : nothingMatches(query);
}

/** The rows the keys move over, in the order drawn: every row of every group shown. */
export function oneOrder(groups: readonly GroupView[]): OneRow[] {
  return groups.flatMap((view) => view.rows);
}
