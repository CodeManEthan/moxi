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

import {
  DAY, folderFace, HOUR, INBOX_DIM, kindWord, pickOf, placeTime, ROW_MAX, samePick, SCRATCH, SCRATCH_SAYS, tilde,
  typedFolder,
} from "./prompt-model.ts";
import type { Clock, InboxOne, Listed, Pick, Place } from "./prompt-model.ts";
import { nameHolders, runningWords } from "./preset-model.ts";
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
export function menuRows(facts: MenuFacts, pick: Pick, now: Date, hour: Clock = HOUR, day: Clock = DAY): MenuRow[] {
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
          detail: "", time: placeTime(one.modified, now, hour, day), hay: folded(`${INBOX_DIM}${one.slug}`, one.path) });
  }
  for (const place of facts.places) {
    const mine = pickOf(place, projects);
    const shown = tilde(place.cwd, home);
    if (mine.kind !== "folder" || kept.has(shown) || out.some((one) => one.id === `folder:${shown}`)) continue;
    const face = folderFace(place.cwd, home, ROW_MAX);
    row({ id: `folder:${shown}`, tab: "oneoff", pick: mine, ...face, detail: "",
          time: placeTime(place.at, now, hour, day), hay: folded(shown, place.cwd) });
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
          detail: tilde(one.root, home), time: placeTime(at.get(`project ${one.key}`) ?? "", now, hour, day), holder,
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

/** A day as a slug starts with it: `2026-11-26`, by the browser's clock. */
export function slugDate(at: Date): string {
  const two = (value: number) => String(value).padStart(2, "0");
  return `${at.getFullYear()}-${two(at.getMonth() + 1)}-${two(at.getDate())}`;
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
