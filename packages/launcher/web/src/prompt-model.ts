// What the launcher's piece on Home shows and sets, worked out with no DOM so the Node
// tests can drive it. prompt.ts draws it.
//
// The piece is a launch form with a few rows drawn: the box is the row `brief`, the line
// above it is the place (`project`, `cwd` or `scratch`), and the chip is `harness`, `model`
// and `effort`. Every other row keeps the value `/api/form` gives it.
//
// Whether projects is there is one value, `withProjects`, worked out once when the piece
// opens. Every project thing hangs on it: the line's face, how a place is drawn and what
// a pick of it sets, the list of all projects and the first open. While it is false a
// place is always a folder and nothing names a project.
//
// The button says where the launch runs and nothing else decides it: the request always
// carries `target`, and `slot` only for a slot picked by its number. A launch in the slot
// the button names by default sends no slot, so the launcher takes the lowest slot with no
// session running when it starts, and a number that went stale between two reads can only mislabel the button.
//
// Every string here goes into the page as text.

import type { ApiResult, FieldDescriptor, FormValue, TimeAt, Times } from "/m/ui/client.js";

import type { LaunchRow } from "./feed.ts";
import {
  followedOf, HARNESS, launchBody, leaveOutChoice, NO_PRESET, outcomeOf, parsePreview, requestOf, same, shownValue,
  slotMadeWords,
} from "./panel.ts";
import type { Choice, Form, FormMode, LaunchBody, Preview, Status } from "./panel.ts";

type Fields = Record<string, unknown>;

function isTable(value: unknown): value is Fields {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

// --- the places ----------------------------------------------------------------------------

/** One place launched in before: the project's key when the launch had one, the folder it
 * started in, and when. */
export interface Place {
  project_key: string | null;
  cwd: string;
  at: string;
}

/** One projects row, as `/api/places` lists it: its key, its kind and its root. */
export interface Listed {
  key: string;
  kind: string;
  root: string;
}

/** One of notes' inbox one-offs: its slug, its folder and when the folder last changed. */
export interface InboxOne {
  slug: string;
  path: string;
  modified: string;
}

/** The value of `/api/places`: the places, newest first, whether the page server would
 * take a project for a launch's place, the user's home folder as the page server sees
 * it ("" when the answer names none), who the page server launches as ("" likewise),
 * every projects row (null without projects), notes' inbox one-offs (null without notes),
 * and why either could not be read ("" when both were). */
export interface Places {
  projects: boolean;
  home: string;
  actor: string;
  places: Place[];
  listed: Listed[] | null;
  inbox: InboxOne[] | null;
  unread: string;
}

const text = (value: unknown): value is string => typeof value === "string" && value !== "";

/** `/api/places`' value, or null when it isn't one or says it could not be read. */
export function parsePlaces(data: unknown): Places | null {
  if (!isTable(data) || data.state !== "up" || !Array.isArray(data.places)) return null;
  const places: Place[] = [];
  for (const row of data.places) {
    if (!isTable(row) || typeof row.cwd !== "string" || row.cwd === "") continue;
    places.push({ project_key: typeof row.project_key === "string" && row.project_key ? row.project_key : null,
                  cwd: row.cwd, at: typeof row.at === "string" ? row.at : "" });
  }
  const listed = Array.isArray(data.listed)
    ? data.listed.filter((row): row is Fields => isTable(row) && text(row.key) && text(row.root))
      .map((row) => ({ key: row.key as string, kind: typeof row.kind === "string" ? row.kind : "", root: row.root as string }))
    : null;
  const inbox = Array.isArray(data.inbox)
    ? data.inbox.filter((row): row is Fields => isTable(row) && text(row.slug) && text(row.path))
      .map((row) => ({ slug: row.slug as string, path: row.path as string,
                       modified: typeof row.modified === "string" ? row.modified : "" }))
    : null;
  return { projects: data.projects === true, home: typeof data.home === "string" ? data.home : "",
           actor: typeof data.actor === "string" ? data.actor : "", places, listed, inbox,
           unread: typeof data.unread === "string" ? data.unread : "" };
}

/** Whether projects is there: the page server would take a project, and its answer lists
 * the projects rows. */
export function withProjects(places: Places | null): boolean {
  return places !== null && places.projects && places.listed !== null;
}

// --- the pick ------------------------------------------------------------------------------

/** Where the launch starts: a project by its key (a projects row of any kind), a folder by
 * its path, a scratch folder the launcher makes, a new inbox folder notes makes at launch,
 * or `choose` while there are several projects and none is picked yet. */
export type Pick =
  | { kind: "project"; key: string }
  | { kind: "folder"; path: string }
  | { kind: "scratch" }
  | { kind: "inbox" }
  | { kind: "choose" };

/** The pick of a scratch folder: a throwaway folder the launcher makes for the session. */
export const SCRATCH_PICK: Pick = { kind: "scratch" };

/** The word for a scratch pick, and what it is, as the line and its menu say them. */
export const SCRATCH = "Scratch";
export const SCRATCH_SAYS = "a throwaway folder";

/** The home folder, as a launch takes it. */
export const HOME = "~";
const HOME_PICK: Pick = { kind: "folder", path: HOME };

/** What a pick of a place sets: its project with projects, when it has one, else its folder. */
export function pickOf(place: Place, projects: boolean): Pick {
  return projects && place.project_key !== null ? { kind: "project", key: place.project_key }
    : { kind: "folder", path: place.cwd };
}

/** The pick a Home that never launched opens on. With projects: the one project there is,
 * `choose` with several, the home folder with none or when they could not be read (null).
 * Without: the home folder. */
export function firstOpen(projects: boolean, keys: readonly string[] | null): Pick {
  if (!projects || keys === null || keys.length === 0) return HOME_PICK;
  return keys.length === 1 ? { kind: "project", key: keys[0] } : { kind: "choose" };
}

/** A request to a module's page, as the client's `api` reads one. */
export type Read = (module: string, path: string) => Promise<ApiResult>;

/** What the line above the box opens with. */
export interface Where {
  withProjects: boolean;
  /** The user's home folder, "" when the places could not be read. */
  home: string;
  /** Who the page server launches as, "" when the places could not be read. */
  actor: string;
  places: Place[];
  /** The answer as read; null when the read failed. */
  read: Places | null;
  pick: Pick;
}

/**
 * Reads the places and works out the line: the newest place when there is one, else the
 * first open, from the projects rows the answer lists. A places read that fails opens on
 * the home folder, with no projects. `shown` says whether the shell lists projects too:
 * without it the line has no projects, whatever the answer says.
 */
export async function openWhere(read: Read, shown = true): Promise<Where> {
  const answer = await read("launcher", "api/places");
  const places = answer.status === 200 ? parsePlaces(answer.data) : null;
  const projects = shown && withProjects(places);
  const rows = places?.places ?? [];
  const home = places?.home ?? "";
  const actor = places?.actor ?? "";
  const pick = rows.length > 0 ? pickOf(rows[0], projects)
    : firstOpen(projects, projects ? (places?.listed ?? []).map((row) => row.key) : null);
  return { withProjects: projects, home, actor, places: rows, read: places, pick };
}

/** Whether the launch has a place: false only while a project is still to be chosen. */
export function placed(pick: Pick): boolean {
  return pick.kind !== "choose";
}

/** The place rows a pick sets: the one it names, with the others emptied, so a launch
 * never names two places. A new inbox folder sets `inbox` to `slug`. */
export function pickValues(pick: Pick, slug = ""): Record<string, FormValue> {
  return { project: pick.kind === "project" ? pick.key : null, cwd: pick.kind === "folder" ? pick.path : null,
           scratch: pick.kind === "scratch" ? "true" : "false", inbox: pick.kind === "inbox" ? slug : null };
}

/** Whether the harness's form has the row `scratch`, so the line's menu offers Scratch. */
export function takesScratch(fields: readonly FieldDescriptor[]): boolean {
  return fields.some((field) => field.name === "scratch" && field.needs_absent !== true);
}

/** Whether the harness's form has the row `inbox` (notes is there), so the line's menu
 * offers a new inbox folder. */
export function takesInbox(fields: readonly FieldDescriptor[]): boolean {
  return fields.some((field) => field.name === "inbox" && field.needs_absent !== true);
}

// --- folders -------------------------------------------------------------------------------

function bare(path: string): string {
  return path.length > 1 ? path.replace(/\/+$/, "") || "/" : path;
}

/** A path with the user's home folder written `~`. `home` is that folder as the page
 * server names it; a path outside it, and every path while `home` is "", comes back as it
 * is, less its closing slashes. */
export function tilde(path: string, home: string): string {
  const said = bare(path);
  const root = bare(home);
  if (root === "" || root === "/") return said;
  if (said === root) return HOME;
  return said.startsWith(`${root}/`) ? `${HOME}${said.slice(root.length)}` : said;
}

/** A folder as the page draws it: the path before its last segment, which is drawn dim, and
 * the folder's own name. */
export interface FolderFace {
  dim: string;
  name: string;
}

/** The longest folder face drawn whole, in characters. */
export const FACE_MAX = 56;

/**
 * A folder's face: home as `~`, split before the last segment. A face longer than `max` is
 * cut in the dim part only, from its middle, keeping the first segment and as many of the
 * segments next to the name as fit: `~/…/deep/name`. The name is never cut.
 */
export function folderFace(path: string, home: string, max = FACE_MAX): FolderFace {
  const shown = tilde(path, home);
  const at = shown.lastIndexOf("/");
  if (at < 0 || shown === "/") return { dim: "", name: shown };
  const dim = shown.slice(0, at + 1);
  const name = shown.slice(at + 1);
  if (shown.length <= max) return { dim, name };
  const parts = dim.slice(0, -1).split("/");
  // An absolute path's first segment is the one after the root.
  const head = parts[0] === "" ? `/${parts[1] ?? ""}` : parts[0];
  const rest = parts.slice(parts[0] === "" ? 2 : 1);
  if (rest.length === 0) return { dim, name };
  const kept: string[] = [];
  let length = head.length + "/…/".length + name.length;
  while (rest.length > 1) {
    const next = rest[rest.length - 1];
    if (length + next.length + 1 > max) break;
    kept.unshift(rest.pop() as string);
    length += next.length + 1;
  }
  return { dim: `${head}/…/${kept.map((part) => `${part}/`).join("")}`, name };
}

/** A typed folder path as a launch takes it, or null: it must start with `/`, `~` or a
 * drive letter (`C:\` or `C:/`). */
export function typedFolder(said: string): string | null {
  const path = said.trim();
  return path.startsWith("/") || path.startsWith("~") || /^[A-Za-z]:[\\/]/.test(path) ? path : null;
}

// --- the line and its menu -----------------------------------------------------------------

/** The word the line above the box gives a place: a projects row's by its kind, a kept
 * inbox folder's, a folder's, or a scratch folder's. */
export type WhereWord = "Project" | "Topic" | "Agent" | "One-off" | "Folder" | typeof SCRATCH;

/** The line above the box: the word, then the dim part and the name of what is picked. */
export interface WhereFace extends FolderFace {
  word: WhereWord;
}

/** What the line knows of the places it may name: the projects rows, by which a key's word
 * is its kind's, and the kept inbox folders, by which a folder that is one reads as that
 * one-off. */
export interface Known {
  listed: readonly Listed[] | null;
  inbox: readonly InboxOne[] | null;
}

const NOTHING_KNOWN: Known = { listed: null, inbox: null };

/** The word for a projects row of `kind`: `Agent` for an agent's home, `Topic` for a topic,
 * else `Project`. */
export function kindWord(kind: string): "Project" | "Topic" | "Agent" {
  return kind === "agent" ? "Agent" : kind === "topic" ? "Topic" : "Project";
}

/** The inbox folder before a kept one-off's slug, what the line shows for a new one, and
 * what a new one is. */
export const INBOX_DIM = "inbox/";
export const NEW_INBOX_FACE = "new folder";
export const NEW_INBOX = "a new inbox folder";

/** The kept inbox folder at `path`, or null. */
export function inboxAt(path: string, inbox: readonly InboxOne[] | null, home: string): InboxOne | null {
  const shown = tilde(path, home);
  return (inbox ?? []).find((one) => tilde(one.path, home) === shown) ?? null;
}

export function whereFace(pick: Pick, home: string, known: Known = NOTHING_KNOWN): WhereFace {
  if (pick.kind === "project") {
    const row = (known.listed ?? []).find((one) => one.key === pick.key);
    return { word: kindWord(row?.kind ?? ""), dim: "", name: pick.key };
  }
  if (pick.kind === "choose") return { word: "Project", dim: "", name: "choose" };
  if (pick.kind === "scratch") return { word: SCRATCH, dim: "", name: SCRATCH_SAYS };
  if (pick.kind === "inbox") return { word: "One-off", dim: INBOX_DIM, name: NEW_INBOX_FACE };
  const kept = inboxAt(pick.path, known.inbox, home);
  if (kept !== null) return { word: "One-off", dim: INBOX_DIM, name: kept.slug };
  return { word: "Folder", ...folderFace(pick.path, home) };
}

/** The face of the button in the box that says where a launch works: ui's icon for it
 * (`project` for a projects row, `session` for an agent, `home` for any other place), the
 * words it shows, its name for a screen reader, and its `title`, the whole path. */
export interface PlaceButton {
  icon: "project" | "home" | "session";
  /** `planner in ` before the place while an agent is on away from its own folder, else "". */
  lead: string;
  dim: string;
  name: string;
  label: string;
  title: string;
}

/** What the button says while several projects are there and none is picked. */
export const AGENT_OR_PROJECT = "Agent or project";

/**
 * The button's face for `pick` with `agent` on (a seat's or a name's, or null): the place,
 * `moxi`; with an agent, `planner in moxi`, or the agent's name alone in its own folder (an
 * agent's projects row with its key); `Agent or project` for `choose`; a new inbox folder as
 * `inbox/<slug>`. A folder's face shortens the dim middle as `folderFace` does; its title
 * and its name for a screen reader give the whole path: `Where it works: Project moxi,
 * agent planner`.
 */
export function placeButton(pick: Pick, agent: string | null, home: string, known: Known = NOTHING_KNOWN,
                            slug = ""): PlaceButton {
  if (pick.kind === "choose") {
    return { icon: "project", lead: "", dim: "", name: AGENT_OR_PROJECT, label: `Where it works: ${AGENT_OR_PROJECT}`, title: "" };
  }
  const face = whereFace(pick, home, known);
  let whole = pick.kind === "folder" ? tilde(pick.path, home) : `${face.dim}${face.name}`;
  let dim = face.dim;
  let name = face.name;
  if (pick.kind === "inbox") {
    whole = `${INBOX_DIM}${slug}`;
    name = slug;
  }
  if (pick.kind === "scratch") {
    whole = SCRATCH;
    name = SCRATCH;
  }
  const word = pick.kind === "scratch" ? "Folder" : face.word;
  const own = agent !== null && pick.kind === "project" && face.word === "Agent" && pick.key === agent;
  const icon = agent !== null ? "session" : pick.kind === "project" ? "project" : "home";
  const said = `Where it works: ${word} ${whole}`;
  if (agent === null || own) return { icon, lead: "", dim, name, label: own ? `${said}, agent ${agent}` : said, title: whole };
  return { icon, lead: `${agent} in `, dim, name, label: `${said}, agent ${agent}`, title: whole };
}

function pickKey(pick: Pick, home: string): string {
  return pick.kind === "project" ? `project ${pick.key}`
    : pick.kind === "folder" ? `folder ${tilde(pick.path, home)}`
      : pick.kind === "scratch" || pick.kind === "inbox" ? pick.kind : "";
}

/** Whether two picks name the same place. */
export function samePick(a: Pick, b: Pick, home: string): boolean {
  return pickKey(a, home) !== "" && pickKey(a, home) === pickKey(b, home);
}

/** When a place was last launched in: the time of day for a launch on `now`'s day in
 * the shown zone, else its day there. Empty for a time that can't be read. */
export function placeTime(at: string, times: Times, now: TimeAt): string {
  if (at === "" || Number.isNaN(Date.parse(at))) return "";
  return times.day(at) === times.day(now) ? times.clock(at) : times.date(at, { now });
}

/** The longest folder a row of the menu draws whole, in characters. */
export const ROW_MAX = 40;

// --- the form's values ---------------------------------------------------------------------

/**
 * What the piece's form holds, as the launcher's panel reads its own form: every row that
 * takes input with the value `/api/form` filled it with, and over those the rows set here
 * (`set`: the brief, the place, the model and the effort). A row this install shows off
 * sends nothing, set or not.
 */
export function formValues(fields: readonly FieldDescriptor[],
                           set: Readonly<Record<string, FormValue>>): Record<string, FormValue> {
  const out: Record<string, FormValue> = {};
  for (const field of fields) {
    if (field.needs_absent === true) continue;
    out[field.name] = field.name in set ? set[field.name] : shownValue(field);
  }
  return out;
}

/** One row's value as text, "" when it is empty. */
export function valueOf(fields: readonly FieldDescriptor[], set: Readonly<Record<string, FormValue>>,
                        name: string): string {
  const value = formValues(fields.filter((field) => field.name === name), set)[name];
  return typeof value === "string" ? value : "";
}

// --- the chip ------------------------------------------------------------------------------

/** The harnesses' names, by the row's value. */
/** A harness as the menu names it; one with no name here is drawn as its value. */
export function harnessName(value: string): string {
  return displayName(value);
}

/** What the chip says for a model left empty. */
export const DEFAULT_MODEL = "default model";

/** The chip's face: the harness, the model, and the effort when one is set. `effort` is
 * null for a harness with no effort row. */
export function chipFace(harness: string, model: string, effort: string | null): string {
  return [harness, model || DEFAULT_MODEL, ...(effort ? [effort] : [])].join(" · ");
}

/** One choice of the chip's menu. An empty `value` is the row's empty state. */
export interface ChipItem {
  value: string;
  label: string;
  current: boolean;
}

/** The chip's menu: three lists side by side. */
export interface ChipMenu {
  harness: ChipItem[];
  /** `Default`, then the names the row offers. */
  model: ChipItem[];
  /** The model set is none of the list's: a full name typed after `older…`. */
  typed: string;
  /** `Default` and the row's levels; null for a harness with no effort row. */
  effort: ChipItem[] | null;
}

/** The label of the choice that empties a row. */
export const DEFAULT_LABEL = "Default";

function choices(field: FieldDescriptor | undefined): string[] {
  const leave = leaveOutChoice(field);
  return (field?.values ?? []).filter((value) => value !== "" && value !== leave);
}

function offered(fields: readonly FieldDescriptor[], name: string): FieldDescriptor | undefined {
  return fields.find((field) => field.name === name && field.needs_absent !== true);
}

/** Whether the form's harness has an effort row. */
export function hasEffort(fields: readonly FieldDescriptor[]): boolean {
  return offered(fields, "effort") !== undefined;
}

/**
 * The chip's menu for the form's fields and the values set now. The harness list is the
 * row's values under their names. The model list leads with `Default`, the way back to the
 * empty value; a harness whose model row offers no names has `Default` alone, and the
 * field after `older…` takes a full name.
 */
export function chipMenu(fields: readonly FieldDescriptor[], harness: string, model: string,
                         effort: string): ChipMenu {
  const item = (value: string, now: string): ChipItem =>
    ({ value, label: value === "" ? DEFAULT_LABEL : value, current: value === now });
  const models = choices(offered(fields, "model"));
  return {
    harness: choices(fields.find((field) => field.name === HARNESS))
      .map((value) => ({ value, label: harnessName(value), current: value === harness })),
    model: ["", ...models].map((value) => item(value, model)),
    typed: model !== "" && !models.includes(model) ? model : "",
    effort: hasEffort(fields) ? ["", ...choices(offered(fields, "effort"))].map((value) => item(value, effort)) : null,
  };
}

// --- where it runs -------------------------------------------------------------------------

/** One slot of `/api/targets`. `choosable` is whether a launch may name it now, a missing
 * one made again at launch; `crashed` that the next launch reserves it for the session that
 * was running in it. `taken` is what the session in it is called, when the launch log knows
 * it; `holder` and `until` (seconds since the epoch) are a live hold's, and `parked` what
 * the session a park reservation keeps the slot for is called. */
export interface Slot {
  number: number;
  state: string;
  choosable: boolean;
  crashed: boolean;
  holder: string | null;
  until: number | null;
  taken: string | null;
  parked: string | null;
}

/** Where a launch runs: a slot (by number, or a new one with `slot` null), the user's own
 * terminal, the background, turns' ACP host (`acp`), or the cloud. `named` says the user
 * picked that slot by its number, so the launch asks for it; a slot that is only the
 * default is not asked for. A cloud session is no launch: cloud starts it, for a link the
 * user opens on claude.ai. */
export type Run =
  | { target: "slot"; slot: number | null; named: boolean }
  | { target: "terminal" }
  | { target: "headless" }
  | { target: "acp" }
  | { target: "cloud" };

/** The launch target whose sessions turns' ACP host runs. */
export const ACP = "acp";

/** What the page calls the place an `acp` launch runs in, wherever it names one: the
 * button's menu, the button, the preview, and the lines on a running launch and a preset. */
export const SESSIONS_PAGE = "Sessions page";

/** What the `Sessions page` row of the button's menu says. */
export const SESSIONS_SAYS = "no terminal, runs under turns' ACP host";

/** Whether `/api/form` names a command for a launch on `acp`: the button's menu then offers
 * the `Sessions page`. */
export function acpOffered(modes: readonly FormMode[]): boolean {
  return modes.some((item) => item.target === ACP && typeof item.mode === "string");
}

/** Where the listing puts a launch by default: a slot, the user's terminal or the
 * background. Turns' ACP host and the cloud are only ever picked. */
export type LaunchRun = Exclude<Run, { target: "acp" | "cloud" }>;

/** The value of `/api/targets`: the slots in number order, and the choice a launch starts
 * with. `unread` says slots is there and its slots could not be read; `cloud` that a
 * session may be started in the cloud; `cloudNotes` that a cloud start may pick its notes. */
export interface Targets {
  slots: Slot[];
  default: LaunchRun;
  unread: boolean;
  cloud: boolean;
  cloudNotes: boolean;
}

/** What the button offers when the slots can't be used or read: no slot, and the command
 * to copy as the choice. */
export const NO_TARGETS: Targets = { slots: [], default: { target: "terminal" }, unread: false, cloud: false,
                                     cloudNotes: false };

/** The same offer where slots is there and its slots could not be read. */
export const UNREAD_TARGETS: Targets = { ...NO_TARGETS, unread: true };

/** The line under the box while the slots could not be read. */
export const SLOTS_UNREAD = "The slots can't be read right now. Your terminal and Headless still work.";

/** `/api/targets`' value. Anything that isn't one, or says the read failed, reads as no
 * slots, unread where the answer says so. The default is a slot only where the answer
 * says a new one can be made. The cloud, and the notes picked for a cloud start, are
 * offered only where the answer says so. */
export function parseTargets(data: unknown): Targets {
  const cloud = isTable(data) && data.cloud_offered === true;
  const cloudNotes = isTable(data) && data.cloud_notes_offered === true;
  return { ...slotTargets(data), cloud, cloudNotes };
}

function slotTargets(data: unknown): Targets {
  if (isTable(data) && data.unread === true) return UNREAD_TARGETS;
  if (!isTable(data) || data.state !== "up" || !Array.isArray(data.slots)) return NO_TARGETS;
  const slots: Slot[] = [];
  for (const row of data.slots) {
    if (!isTable(row) || typeof row.number !== "number" || !Number.isInteger(row.number)) continue;
    slots.push({
      number: row.number, state: typeof row.state === "string" ? row.state : "",
      choosable: row.choosable === true, crashed: row.crashed === true,
      holder: typeof row.holder === "string" && row.holder !== "" ? row.holder : null,
      until: typeof row.until === "number" ? row.until : null,
      taken: isTable(row.taken_by) && typeof row.taken_by.label === "string" ? row.taken_by.label : null,
      parked: isTable(row.parked) && typeof row.parked.label === "string" ? row.parked.label : null,
    });
  }
  slots.sort((a, b) => a.number - b.number);
  const first = isTable(data.default) ? data.default : {};
  if (first.target !== "slot" || data.new_slot !== true) return { ...NO_TARGETS, slots };
  const free = slots.find((slot) => slot.choosable && slot.number === first.slot);
  return { ...NO_TARGETS, slots, default: { target: "slot", slot: free ? free.number : null, named: false } };
}

/** What the button offers after a request for `/api/targets` got no answer to read. The
 * slots are unread only if the reading before it (`last`) had slots, or had them unread:
 * a request that failed can't say whether slots is there. */
export function afterNoAnswer(last: Targets | null): Targets {
  return last !== null && (last.unread || last.default.target === "slot") ? UNREAD_TARGETS : NO_TARGETS;
}

function sameRun(a: Run, b: Run): boolean {
  return a.target === b.target && (a.target !== "slot" || (b.target === "slot" && a.slot === b.slot));
}

/** What the Cloud row says. */
export const CLOUD_SAYS = "a Claude Code session on claude.ai, started from a link";
/** Why the Cloud row is dim: Scratch on the line, or a brief file set. */
export const CLOUD_NO_SCRATCH = "needs a project or a folder in a git checkout";
export const CLOUD_NO_FILE = "starts from the text in the box; clear the brief file first";

/** Why the Cloud row can't be picked now, as its row says it, the two cases the page can
 * tell without asking: Scratch on the line (a throwaway folder is no git checkout) and a
 * brief file set (a cloud session starts from the box's text); null when it can. Any
 * other place is sent, and cloud answers it. */
export function cloudDim(pick: Pick | null, briefFile: string | null): string | null {
  if (pick?.kind === "scratch") return CLOUD_NO_SCRATCH;
  if (briefFile !== null && briefFile !== "") return CLOUD_NO_FILE;
  return null;
}

/** Where the launch runs now: the user's pick while the listing still offers it, else the
 * default. With no pick (null) it is always the default, so nothing carries over. Cloud is
 * offered while the listing says so and `dim` (`cloudDim`'s answer) is null; the pick is
 * held, so Cloud comes back once the place or the file that dimmed it goes. */
export function runOf(targets: Targets, picked: Run | null, dim: string | null = null): Run {
  if (picked === null) return targets.default;
  if (picked.target === "cloud") return targets.cloud && dim === null ? picked : targets.default;
  if (picked.target !== "slot") return picked;
  return targets.slots.some((slot) => slot.number === picked.slot && slot.choosable) ? picked : targets.default;
}

/** Where a launch runs, as the words after its verb: `in slot 3`, `in a new slot`, `in your
 * terminal`, `headless`, `on the Sessions page` or `in the cloud`. */
export function runWords(run: Run): string {
  if (run.target === "terminal") return "in your terminal";
  if (run.target === "headless") return "headless";
  if (run.target === "acp") return `on the ${SESSIONS_PAGE}`;
  if (run.target === "cloud") return "in the cloud";
  return run.slot === null ? "in a new slot" : `in slot ${run.slot}`;
}

/** One name in a project preset's comms name sequence, as `/api/agent-names` sends it. */
export interface AgentNameEntry {
  name: string;
  state: string;
  source: string;
}

/** One project preset's name sequence from `/api/agent-names`. */
export interface ProjectAgentNames {
  preset: string;
  next: string;
  then: string;
  names: AgentNameEntry[];
}

/** One seat preset's held state from `/api/agent-names`. */
export interface SeatAgentName {
  preset: string;
  identity: string;
  state: string;
}

/** The value of `/api/agent-names`. */
export interface AgentNames {
  state: "up" | "error";
  detail: string | null;
  comms: boolean;
  checked: boolean;
  projects: ProjectAgentNames[];
  seats: SeatAgentName[];
}

/** `/api/agent-names`'s value, or null when it isn't one. */
export function parseAgentNames(data: unknown): AgentNames | null {
  if (!isTable(data) || (data.state !== "up" && data.state !== "error")) return null;
  const projects: ProjectAgentNames[] = [];
  if (Array.isArray(data.projects)) {
    for (const item of data.projects) {
      if (!isTable(item) || typeof item.preset !== "string" || typeof item.next !== "string"
          || typeof item.then !== "string" || !Array.isArray(item.names)) continue;
      const names = item.names
        .filter((row): row is Fields => isTable(row) && typeof row.name === "string"
          && typeof row.state === "string" && typeof row.source === "string")
        .map((row) => ({ name: row.name as string, state: row.state as string, source: row.source as string }));
      projects.push({ preset: item.preset, next: item.next, then: item.then, names });
    }
  }
  const seats: SeatAgentName[] = [];
  if (Array.isArray(data.seats)) {
    for (const item of data.seats) {
      if (!isTable(item) || typeof item.preset !== "string" || typeof item.identity !== "string"
          || typeof item.state !== "string") continue;
      seats.push({ preset: item.preset, identity: item.identity, state: item.state });
    }
  }
  return {
    state: data.state, detail: typeof data.detail === "string" ? data.detail : null,
    comms: data.comms === true, checked: data.checked === true, projects, seats,
  };
}

/** The next free comms name for the applied preset, or null when no project preset is
 * applied, the form already holds an identity, `/api/agent-names` gave none (including
 * when comms is not installed), or the rows drawn for the launch's target (`fields`, from
 * `fieldsFor`) leave the identity row out, as a Grok launch's in a terminal or a slot. */
export function nextAgentName(names: AgentNames | null, choice: Choice, identity: string,
                              fields: readonly FieldDescriptor[] = []): string | null {
  if (choice.kind !== "project" || identity !== "" || names === null || names.state !== "up" || !names.comms) {
    return null;
  }
  if (fields.some((field) => field.name === "identity" && field.needs_absent === true)) return null;
  return names.projects.find((item) => item.preset === choice.name)?.next ?? null;
}

/** When a preview resolves another comms name than the button promised, or none, the
 * button relabels itself for a second press instead of launching. `now` is the preview's
 * name, null when it fills none (a launch that can't run under a comms name here), and
 * then the button names none. `taken` says the promised name was taken: false when the
 * preview's name comes before it in the names `/api/agent-names` listed (one freed since,
 * or a launch whose scope was typed), so the button says the name changed instead. A
 * relabel holds for the `harness` and `target` it was made for. */
export interface NameRelabel {
  preset: string;
  was: string;
  now: string | null;
  taken: boolean;
  harness: string;
  target: string;
}

/** Returns a relabel when a project preset press promised `expected` and the preview
 * resolved another sequence-filled identity, or filled none; null when the launch should
 * proceed as usual. `names` is the `/api/agent-names` read the promise came from. */
export function relabelOf(expected: string | null, preview: Preview, choice: Choice,
                          names: AgentNames | null = null): NameRelabel | null {
  if (choice.kind !== "project" || expected === null) return null;
  const harness = preview.harness ?? "";
  const target = preview.target ?? "";
  if (preview.identity === null) {
    return { preset: choice.name, was: expected, now: null, taken: false, harness, target };
  }
  if (!preview.identity_filled || preview.identity === expected) return null;
  const listed = (names?.projects.find((item) => item.preset === choice.name)?.names ?? []).map((row) => row.name);
  const now = listed.indexOf(preview.identity);
  const taken = now === -1 || now > listed.indexOf(expected);
  return { preset: choice.name, was: expected, now: preview.identity, taken, harness, target };
}

/** The button's words: with a project preset's next comms name, `Launch <name>` (or
 * `<was> was taken · Launch <name>` after a taken-name relabel, `Name changed from <was> ·
 * Launch <name>` after another), and `Copy command for <name>` in a terminal; otherwise
 * the act and where it runs. */
export function buttonWords(run: Run, agentName: string | null = null, was: string | null = null,
                            taken = true): string {
  if (agentName !== null && run.target !== "cloud") {
    const base = run.target === "terminal" ? `Copy command for ${agentName}` : `Launch ${agentName}`;
    if (was === null) return base;
    return taken ? `${was} was taken · ${base}` : `Name changed from ${was} · ${base}`;
  }
  return run.target === "terminal" ? "Copy command" : `Launch ${runWords(run)}`;
}

/** One row of the button's menu. `run` is what a pick of it sets, null for a slot that
 * can't be launched in now, or for Cloud while it is dim. */
export interface RunRow {
  lead: string;
  words: string;
  run: Run | null;
  current: boolean;
}

/** The button's menu: the slots, then the choices that need none. */
export interface RunMenu {
  slots: RunRow[];
  others: RunRow[];
}

/** What a slot's row says: `free`, `taken · <label>`, `crashed, reserved at the next
 * launch`, `held for <holder> until <time>` (with ` · parked <label>` for a park's
 * reservation), `missing, made again at launch` or `not running`. */
export function slotWords(slot: Slot, times: Times): string {
  if (slot.state === "occupied") return slot.taken === null ? "taken" : `taken · ${slot.taken}`;
  if (slot.crashed) return "crashed, reserved at the next launch";
  if (slot.holder !== null) {
    const until = slot.until === null ? "" : ` until ${times.clock(slot.until)}`;
    return `held for ${slot.holder}${until}${slot.parked === null ? "" : ` · parked ${slot.parked}`}`;
  }
  if (slot.state === "missing") return slot.choosable ? "missing, made again at launch" : "not running";
  return slot.choosable ? "free" : "not free";
}

/**
 * The menu for the listing and the choice made now. Each slot in number order, clickable
 * while a launch may name it. `A new slot` is offered only while no slot can be chosen: a
 * launch that names no slot takes the lowest such one, so with one there the row would
 * not do what it says. Then the terminal and the background, which need no slot, the
 * `Sessions page` while `acp` says the form names a command there (`acpOffered`) or it is
 * the choice now, and Cloud where the listing offers it: dim, with `dim` as its words,
 * while `cloudDim` says why it can't be picked.
 */
export function runMenu(targets: Targets, run: Run, times: Times, dim: string | null = null,
                        acp = false): RunMenu {
  const slots: RunRow[] = targets.slots.map((slot) => ({
    lead: `Slot ${slot.number}`, words: slotWords(slot, times),
    run: slot.choosable ? { target: "slot", slot: slot.number, named: true } : null,
    current: run.target === "slot" && run.slot === slot.number,
  }));
  if (targets.default.target === "slot" && targets.default.slot === null) {
    slots.push({ lead: "A new slot", words: "", run: targets.default, current: sameRun(run, targets.default) });
  }
  return { slots, others: [
    { lead: "Your terminal", words: "copies the command for you to paste", run: { target: "terminal" },
      current: run.target === "terminal" },
    { lead: "Headless", words: "no terminal, runs in the background", run: { target: "headless" },
      current: run.target === "headless" },
    ...(acp || run.target === ACP ? [{ lead: SESSIONS_PAGE, words: SESSIONS_SAYS, run: { target: ACP } as Run,
                                       current: run.target === ACP }] : []),
    ...(targets.cloud ? [{ lead: "Cloud", words: dim ?? CLOUD_SAYS, run: dim === null ? { target: "cloud" } as Run : null,
                           current: run.target === "cloud" }] : []),
  ] };
}

/** How old a read of `/api/targets` may be when the button is pressed, in milliseconds. */
export const TARGETS_FRESH_MS = 5000;

// --- the request ---------------------------------------------------------------------------

/** The rows the button sets, which no line under the box names. */
export const PLACED = ["target", "slot"] as const;

/** The rows whose text or file a launch sends as its session's first turn. */
export const FIRST_TURN = ["brief", "brief_file", "handoff"] as const;

/** The brief file set through the `+`, or null while none is. */
export function briefFileOf(set: Readonly<Record<string, FormValue>>): string | null {
  const file = set.brief_file;
  return typeof file === "string" && file.trim() !== "" ? file.trim() : null;
}

/**
 * The handoff the launch sends: the one set through the `+` (`set.handoff`; "" is one
 * cleared there), else the one the form is filled with, from the user's defaults or the
 * applied preset. Null for none, and where the form has no `handoff` row. The line under
 * the box shows exactly this, so what is sent is what Home shows.
 */
export function handoffOf(fields: readonly FieldDescriptor[], set: Readonly<Record<string, FormValue>>): string | null {
  const field = offered(fields, "handoff");
  if (field === undefined) return null;
  const value = Object.hasOwn(set, "handoff") ? set.handoff : shownValue(field);
  return typeof value === "string" && value.trim() !== "" ? value.trim() : null;
}

/**
 * The handoff the piece holds (as `handoffOf` reads it from `set.handoff`) once a preset is
 * picked or applied, another or the same again: a cleared one ("") is let go, so the handoff
 * the form is filled with for that preset, or by the user's defaults, shows and is sent. A
 * handoff set through the `+` stays, as a brief file set there does.
 */
export function handoffAtPreset(handoff: string | null): string | null {
  return handoff === "" ? null : handoff;
}

/**
 * The handoff the piece holds once a launch started, given the one it held at the press
 * (`sent`): one set through the `+`, or a Clear ("") made for that launch, is let go, unless
 * it was changed since, so the form's own shows again and goes with the next launch. A
 * Clear covers the one launch it was made for.
 */
export function handoffAtLaunch(handoff: string | null, sent: string | null): string | null {
  return sent !== null && handoff === sent ? null : handoff;
}

/**
 * The handoff the piece holds once a launch went out as a copied command, given the one it
 * held at the press (`sent`): a Clear ("") made for that launch is let go, as after a launch
 * that started, so the form's own shows again and goes with the next launch. One set through
 * the `+` stays, as a brief file and the box's text do after a copy.
 */
export function handoffAtCopy(handoff: string | null, sent: string | null): string | null {
  return sent === "" && handoff === "" ? null : handoff;
}

/** The built-in tools the Options panel draws a line for, in its order. No route lists a
 * harness's tools, so a tool not here is drawn only as one of the rules it is named in. */
export const BUILT_IN_TOOLS = ["Bash", "Read", "Edit", "Write", "Glob", "Grep", "WebFetch", "WebSearch", "Task"] as const;

/**
 * The launch as `/api/preview` and `/api/launch` take it: the whole form, as the launcher's
 * panel sends its own, with where it runs set from `run` alone. `target` always has its
 * value; `slot` has one only for a slot picked by its number, and is otherwise left out
 * where the form has the row. The first turn is what the piece shows: a brief file set
 * through the `+` (`set.brief_file`), else the box's text, and beside either the handoff
 * the line under the box shows (`handoffOf`). Of the rows in `FIRST_TURN` the request holds
 * `brief_file` alone while a file is set, else `brief` alone, with the box's text, and only
 * while the box has text; and `handoff` while one is shown. Every other such row the form
 * has is left out, whatever the form filled it with or withheld, so nothing the piece does
 * not show is sent as the first turn; a handoff cleared is left out, so the user's defaults
 * or the preset can't give it. Any other
 * text `/api/form` withheld, which the piece does not draw, is kept as the layers give it.
 * The request names the one preset `choice` applies, whose values `fields` are filled
 * with. It says it starts off the user's usual permissions exactly when one of its
 * permission rows does, against `base` (see `offPosture`): the same harness's form read
 * with no preset, which is `fields` when none is applied. `filled` names the rows of `set`
 * filled from the last launch, which the request names in its own `filled`. `send` names
 * the withheld first-turn rows the user chose to send (`Send it too`): such a row left
 * empty goes in neither list, so the launch takes the text the layers give it; a brief
 * file set through the `+` still leaves the brief out.
 */
export function launchRequest(fields: readonly FieldDescriptor[], form: Form | null,
                              set: Readonly<Record<string, FormValue>>, run: Run,
                              base: readonly FieldDescriptor[] = fields, choice: Choice = NO_PRESET,
                              filled: readonly string[] = [], send: readonly string[] = []): LaunchBody {
  const values = formValues(fields, set);
  const slotted = "slot" in values;
  for (const name of PLACED) delete values[name];
  const file = briefFileOf(set);
  const box = file === null && typeof set.brief === "string" && set.brief !== "" ? set.brief : null;
  const turn: Record<string, string | null> = { brief: box, brief_file: file, handoff: handoffOf(fields, set) };
  for (const name of FIRST_TURN) if (name in values) values[name] = turn[name] ?? null;
  const withheld = new Set((form?.rows ?? []).filter((row) => row.withheld).map((row) => row.name));
  const kept = new Set([...withheld].filter((name) => !(FIRST_TURN as readonly string[]).includes(name)
    || (name === "brief" && file === null && send.includes(name))));
  const request = requestOf(fields, values, withheld, kept);
  request.values.target = run.target;
  if (run.target === "slot" && run.named && run.slot !== null) request.values.slot = String(run.slot);
  else if (slotted) request.leave_out.push("slot");
  const body = launchBody(choice, request, offPosture(fields, base, set).length > 0);
  if (filled.length > 0) body.filled = [...filled];
  return body;
}

// --- the permission rows ---------------------------------------------------------------------

/** A row's value as the launch takes it: a row left empty launches with its shipped default. */
export function launchedValue(field: FieldDescriptor, value: FormValue): FormValue {
  if (Array.isArray(value) || field.optional_value === true) return value;
  if (field.type === "bool") return value === "true" ? "true" : "false";
  if (value === null || value === "" || value === leaveOutChoice(field)) {
    return typeof field.default === "string" && field.default !== "" ? field.default : null;
  }
  return value;
}

/**
 * The permission rows the launch would start off the user's usual value, by name, in the
 * fields' order. `fields` and `set` are the form and the rows set over it, as the request
 * is built from them; `base` is the same harness's form read with no preset, whose fill is
 * each row's usual value: the user's own default for it, else the shipped one. A row sent
 * with another value, or left out where the user's default is not the shipped one, is off.
 */
export function offPosture(fields: readonly FieldDescriptor[], base: readonly FieldDescriptor[],
                           set: Readonly<Record<string, FormValue>>): string[] {
  const values = formValues(fields, set);
  const usual = new Map(base.map((field) => [field.name, field]));
  return fields.filter((field) => field.posture === true && field.name in values).filter((field) => {
    const mine = usual.get(field.name) ?? { ...field, value: undefined, value_items: undefined };
    return !same(launchedValue(field, values[field.name]), launchedValue(mine, shownValue(mine)));
  }).map((field) => field.name);
}

// --- the values that can do harm -----------------------------------------------------------

/** The second sentence under a value that can do harm, picked by hand. */
export const CONFIRMED = "Confirmed for this launch only.";

/** What each value that can do harm does, by row and value: the first sentence under it. */
export const DANGER_SAYS: Readonly<Record<string, Readonly<Record<string, string>>>> = {
  permission_mode: { bypassPermissions: "Every tool runs without asking, whatever the mode and the rules say." },
  sandbox: { "danger-full-access": "Commands run with no sandbox: they can read and change anything your account can." },
};

/** The two sentences under a value that can do harm: what it does, from the map, else the
 * row's help text, then that it holds for this launch alone. */
export function dangerSentences(field: FieldDescriptor, value: string): [string, string] {
  const said = DANGER_SAYS[field.name];
  if (said !== undefined && Object.hasOwn(said, value)) return [said[value], CONFIRMED];
  return [typeof field.doc === "string" ? field.doc : "", CONFIRMED];
}

// --- the launch, and the lines under the box -----------------------------------------------

/** One line under the box. `name` says which line it is, for the page to mark it; `dim`
 * is a note, `warning` in the warning colour, `problem` what stopped the launch. `command`
 * is a command drawn under the line for the user to copy by hand; `link` a link the user
 * opens, drawn as `Open the session` after the line's text and under it to copy by hand.
 * `request` is the launch the line links to in Home's Launches list. */
export interface Line {
  name: "starting" | "started" | "failed" | "refused" | "used" | "late" | "stopped" | "copied" | "not-copied"
    | "warning" | "left-out" | "cloud" | "cloud-ready";
  tone: "plain" | "dim" | "warning" | "problem";
  text: string;
  command?: string;
  link?: string;
  request?: string;
}

/**
 * A launch from the button, or a resume from the `+`, from the press to its end. `act` says
 * which, for the words of its lines.
 * - `idle`: nothing under way; the button is back, with the lines of the last launch.
 * - `pressed`: the preview or the launch is being asked; the button is off.
 * - `starting`: a job runs the launch and its row is followed; the button is off.
 * - `late`: the row should have started by now; the button is back and the row is still
 *   followed, so a later start or failure replaces the line.
 */
export interface Flight {
  phase: "idle" | "pressed" | "starting" | "late";
  lines: Line[];
  /** The preview's notes, drawn dim under the lines. */
  notes: Line[];
  /** The status path followed while `starting` or `late`. */
  status: Status | null;
  /** The launch started, so the box is to be emptied. */
  started: boolean;
  act: "launch" | "resume";
}

export const IDLE: Flight = { phase: "idle", lines: [], notes: [], status: null, started: false, act: "launch" };

/** The press: the button goes off and the last launch's lines go. */
export const PRESSED: Flight = { ...IDLE, phase: "pressed" };

/** What the button shows while a launch is under way. */
export const STARTING = "Starting…";

/** Whether the button is off: from a press to the first end of its launch. */
export function inFlight(flight: Flight): boolean {
  return flight.phase === "pressed" || flight.phase === "starting";
}

/** Whether the launch's row is still read. */
export function following(flight: Flight): boolean {
  return flight.status !== null && (flight.phase === "starting" || flight.phase === "late");
}

function ended(lines: Line[], notes: Line[] = []): Flight {
  return { ...IDLE, lines, notes };
}

function sentence(problem: string, hint: string): string {
  const said = problem.replace(/[.\s]+$/, "");
  return hint ? `${said}. ${hint}` : said;
}

/** Home's own line for a refusal, by its code, where the launcher's words are written for
 * its command line. `no-brief` is a headless launch from an empty box. */
export const HOME_REFUSALS: Readonly<Record<string, string>> = {
  "no-brief": "A headless launch needs something to do. Type what the agent should do, then launch.",
};

/** What stopped a launch before it ran: Home's line for the refusal's code when it has
 * one, else the launcher's words, `<problem>. <hint>`. */
export function refusalWords(found: { code?: string; problem: string; hint: string }): string {
  if (found.code !== undefined && Object.hasOwn(HOME_REFUSALS, found.code)) return HOME_REFUSALS[found.code];
  return sentence(found.problem, found.hint);
}

/** Home's line for a preset row's `Launch` while the line above the box names no place yet. */
export const NO_PLACE = "Choose where the agent starts on the line above the box, then launch.";

/** Home's line for a preset row's `Launch` when the launch form for the preset could not be
 * read; `why` is what the read met, "" when it said nothing. */
export function formUnread(why: string): string {
  return why === "" ? "The launch form for this preset can't be read." : `The launch form can't be read: ${why}.`;
}

/** A launch that never left the page, with the line that says why. */
export function notLaunched(text: string): Flight {
  return ended([{ name: "refused", tone: "problem", text }]);
}

export const FAILED = "The launch failed: ";

function failed(reason: string, notes: Line[] = []): Flight {
  return ended([{ name: "failed", tone: "problem", text: `${FAILED}${reason}` }], notes);
}

/** The preview's notes: each warning, and the rows the launch leaves out. The rows the
 * button sets are never named, since the button already says where the launch runs. */
export function notesOf(preview: Preview): Line[] {
  const left = preview.left_out.filter((name) => !(PLACED as readonly string[]).includes(name));
  return [
    ...preview.warnings.map((text): Line => ({ name: "warning", tone: "dim", text })),
    ...(left.length ? [{ name: "left-out", tone: "dim", text: `Left out: ${left.join(", ")}` } as Line] : []),
  ];
}

/** What a preview's answer asks for next: the launch with its ticket, the command copied,
 * or nothing, with the lines that say why. */
export type Previewed =
  | { next: "launch"; ticket: string; notes: Line[]; preview: Preview }
  | { next: "copy"; command: string; notes: Line[]; preview: Preview }
  | { next: "end"; flight: Flight };

function unanswered(result: ApiResult): string {
  if (result.status === 0) return "no answer from the shell";
  const said = isTable(result.data) && typeof result.data.error === "string" ? `: ${result.data.error}` : "";
  return `the launcher's page server answered ${result.status}${said}`;
}

/** Reads `/api/preview`'s answer. A refused preview ends the launch with each refusal. */
export function previewed(result: ApiResult): Previewed {
  const preview = result.status === 200 ? parsePreview(result.data) : null;
  if (preview === null) return { next: "end", flight: failed(unanswered(result)) };
  if (preview.refused.length > 0) {
    return { next: "end",
             flight: ended(preview.refused.map((found) => ({ name: "refused", tone: "problem", text: refusalWords(found) }))) };
  }
  const notes = notesOf(preview);
  if (preview.command !== null) return { next: "copy", command: preview.command, notes, preview };
  if (preview.ticket !== null) return { next: "launch", ticket: preview.ticket, notes, preview };
  return { next: "end", flight: failed("the launcher's page server gave no ticket to launch with", notes) };
}

export const COPIED = "Copied. Paste it in your terminal.";
export const NOT_COPIED = "The browser did not let this page copy. Copy the command from here and paste it in your terminal:";

/** The end of a launch in the user's terminal: the command is copied, or shown to copy. */
export function copied(command: string, done: boolean, notes: Line[]): Flight {
  return ended([done ? { name: "copied", tone: "plain", text: COPIED }
    : { name: "not-copied", tone: "plain", text: NOT_COPIED, command }], notes);
}

/** The line while a job starts the launch: the slot when the button named one. */
export function startingWords(run: Run): string {
  return run.target === "slot" && run.slot !== null ? `Starting in slot ${run.slot}…` : STARTING;
}

/**
 * Reads `/api/launch`'s answer for a launch sent with `run`. 202 starts the follow. A
 * refusal ends it with the refusal's words, a ticket used already with the answer's own
 * text, and a terminal launch's answer with its command to copy (`copy`).
 */
export function launched(result: ApiResult, run: Run, notes: Line[]):
    { flight: Flight; copy: string | null } {
  const outcome = outcomeOf(result);
  switch (outcome.kind) {
    case "started":
      return { copy: null, flight: { phase: "starting", lines: [{ name: "starting", tone: "plain", text: startingWords(run) }], notes,
                                     status: outcome.status, started: false, act: "launch" } };
    case "refused":
      if (outcome.command !== null) return { copy: outcome.command, flight: PRESSED };
      return { copy: null, flight: ended([{ name: "refused", tone: "problem", text: refusalWords(outcome.refusal) }], notes) };
    case "command":
      return { copy: outcome.command, flight: PRESSED };
    case "used":
      return { copy: null, flight: ended([{ name: "used", tone: "problem", text: outcome.text }], notes) };
    default:
      return { copy: null, flight: failed(outcome.text, notes) };
  }
}

/** The launch states that mean the session started. */
export const LAUNCHED: readonly string[] = ["started", "ready", "sending", "first-sent"];

export const LATE = "Not started yet, and it should have been by now. Launches, below, lists it.";
export const STOPPED = "Stopped watching this launch. Launches, below, lists it.";

/** Home's Launches list as those two lines name it. */
export const LAUNCHES_LIST = "Launches";

/** A line's text around the Launches list's name, for the box to make the name a link to
 * the launch's row; null for a line that does not send the user there. */
export function aroundLaunches(line: Line): [string, string] | null {
  const at = (line.name === "late" || line.name === "stopped") && line.request ? line.text.indexOf(LAUNCHES_LIST) : -1;
  return at < 0 ? null : [line.text.slice(0, at), line.text.slice(at + LAUNCHES_LIST.length)];
}

/** `Started in slot 2 · 19:06`, `Started headless · 19:06` or `Started on the Sessions page
 * · 19:06`, from what the row records; `word` leads in place of `Started`. */
export function startedWords(row: LaunchRow, times: Times, word = "Started"): string {
  const at = Number.isNaN(Date.parse(row.created_at)) ? "" : ` · ${times.clock(row.created_at)}`;
  const where = row.target === "slot" ? (row.slot ? ` in slot ${row.slot}` : " in a slot")
    : row.target === "headless" ? " headless" : row.target === ACP ? ` ${runWords({ target: ACP })}` : "";
  return `${word}${where}${at}`;
}

/**
 * A followed launch after one read of its status path. A row that started ends the launch
 * and empties the box, its line saying so when slots made a new slot for it; a failed row, or a refusal met before the row was written, ends it
 * with the reason: the sentence recorded for the failure, else the row's reason word. A row
 * that reads stale while it is still starting gives the button back and is followed on. No
 * row yet, or a read that failed, changes nothing. A resume's lines say `Resumed` and `The
 * resume failed`.
 */
export function followed(flight: Flight, result: ApiResult, times: Times): Flight {
  if (!following(flight)) return flight;
  const resume = flight.act === "resume";
  const fail = (reason: string): Flight => resume ? resumeFailed(reason, flight.notes) : failed(reason, flight.notes);
  const read = followedOf(result);
  if (read.kind === "refused") return fail(refusalWords(read.refusal));
  if (read.kind !== "row") return flight;
  const row = read.row;
  if (LAUNCHED.includes(row.state)) {
    const made = slotMadeWords(read);
    const text = startedWords(row, times, resume ? RESUMED : "Started") + (made === null ? "" : ` · ${made}`);
    return { ...ended([{ name: "started", tone: "plain", text }], flight.notes), started: true };
  }
  if (row.state === "failed") {
    return fail(read.why || row.reason || "the launcher gave no reason");
  }
  if (row.stale === true && flight.phase === "starting") {
    return { ...flight, phase: "late", lines: [{ name: "late", tone: "plain", text: LATE, request: row.request_id }] };
  }
  return flight;
}

/** The end of the follow: the row never came, or never left its first state. */
export function stopped(flight: Flight): Flight {
  if (!following(flight)) return flight;
  return ended([{ name: "stopped", tone: "plain", text: STOPPED, request: flight.status?.request }], flight.notes);
}

/** An edit of the box: the lines of a launch that has ended go, and a late launch is no
 * longer followed. The lines of a launch still starting stay. */
export function edited(flight: Flight): Flight {
  return inFlight(flight) ? flight : IDLE;
}

// --- a resume from the `+` -------------------------------------------------------------------

/** The line while a resume's job starts it. */
export const RESUMING = "Resuming…";
/** The word that leads the line of a resume that started. */
export const RESUMED = "Resumed";
export const RESUME_FAILED = "The resume failed: ";

function resumeFailed(reason: string, notes: Line[] = []): Flight {
  return ended([{ name: "failed", tone: "problem", text: `${RESUME_FAILED}${reason}` }], notes);
}

/**
 * Reads `/api/resume`'s answer. 202 starts the follow of the new launch's row, with the
 * resume's words. A refusal ends it with `<problem>. <hint>`, a request used already with
 * the answer's own text, and a terminal launch's answer with its command to copy (`copy`).
 */
export function resumeSent(result: ApiResult): { flight: Flight; copy: string | null } {
  const outcome = outcomeOf(result);
  switch (outcome.kind) {
    case "started":
      return { copy: null, flight: { phase: "starting", lines: [{ name: "starting", tone: "plain", text: RESUMING }],
                                     notes: [], status: outcome.status, started: false, act: "resume" } };
    case "refused":
      if (outcome.command !== null) return { copy: outcome.command, flight: PRESSED };
      return { copy: null, flight: ended([{ name: "refused", tone: "problem", text: refusalWords(outcome.refusal) }]) };
    case "command":
      return { copy: outcome.command, flight: PRESSED };
    case "used":
      return { copy: null, flight: ended([{ name: "used", tone: "problem", text: outcome.text }]) };
    default:
      return { copy: null, flight: resumeFailed(outcome.text) };
  }
}

// --- a session started in the cloud ---------------------------------------------------------

/** The dim line under the box while Cloud is picked. */
export const CLOUD_NOTE = "A cloud session gets the place and the text in the box. Its permission mode is picked on claude.ai when you open the link.";
/** The line under the box while cloud gets the session ready. */
export const CLOUD_STARTING = "Getting the cloud session ready…";
/** The words of the link to the session. */
export const OPEN_SESSION = "Open the session";
export const CLOUD_FAILED = "The cloud start failed: ";

/** The press of the button set to Cloud: the button goes off, and a line says cloud is at work. */
export const CLOUD_PRESSED: Flight = { ...PRESSED, lines: [{ name: "starting", tone: "plain", text: CLOUD_STARTING }] };

/** What a cloud start sends of its notes: `notes`, the other projects' notes picked, and
 * `own_notes` false to leave the project's own out; each only when it is not cloud's
 * default. */
export interface NotesSent {
  notes?: string[];
  own_notes?: false;
}

/** A cloud start as `/api/cloud-start` takes it. */
export interface CloudRequest extends NotesSent {
  project?: string;
  cwd?: string;
  scratch?: boolean;
  task?: string;
}

/** What a cloud start sends: the place the line names, as a launch request carries it
 * (`pickValues`), the box's text (`brief` in `set`) as the task, and the notes picked
 * (`notesSent`'s answer) where they differ from cloud's default; an empty box sends no
 * task. Nothing else the piece sets goes with it. */
export function cloudRequest(pick: Pick, set: Readonly<Record<string, FormValue>>,
                             notes: NotesSent = {}): CloudRequest {
  const place = pickValues(pick);
  const body: CloudRequest = {};
  if (typeof place.project === "string" && place.project !== "") body.project = place.project;
  if (typeof place.cwd === "string" && place.cwd !== "") body.cwd = place.cwd;
  if (place.scratch === "true") body.scratch = true;
  if (typeof set.brief === "string" && set.brief !== "") body.task = set.brief;
  if (notes.notes !== undefined && notes.notes.length > 0) body.notes = [...notes.notes];
  if (notes.own_notes === false) body.own_notes = false;
  return body;
}

// --- the notes a cloud session gets ----------------------------------------------------------

/** The dim line under the box while Cloud is picked and its notes can be picked. */
export const CLOUD_NOTES_NOTE = "A cloud session gets the place, the text in the box and the notes picked here. Its permission mode is picked on claude.ai when you open the link.";
/** The Notes line's word, its face while the choices are read, and with nothing picked. */
export const NOTES_WORD = "Notes";
export const NOTES_READING = "reading…";
export const NOTES_NONE = "none";
/** The own row's words in the menu. */
export const OWN_NOTES_WORDS = "this project's notes, given by default";
/** The Notes line after a read of the choices that failed. */
export const NOTES_UNREAD = "couldn't read the choices; this project's notes go by default";

/** One notes choice, as cloud gives it: the place's own project's (`own`) or another's,
 * whether it may be picked, and why not when it may not. */
export interface NotesChoice {
  name: string;
  label: string;
  own: boolean;
  pickable: boolean;
  reason: string;
}

/** What `/api/cloud-notes` answers, as the line reads it. `offered` false is a cloud that
 * takes no notes pick; `available` false is notes cloud can't give, with its `reason`;
 * `placeRefused` cloud's refusal of a place in the notes repo. */
export interface NotesChoices {
  offered: boolean;
  available: boolean;
  reason: string;
  placeRefused: string | null;
  choices: NotesChoice[];
}

/** The picks on the Notes line: whether the own row is picked, and the other names picked,
 * in the order they were picked, held by name across a place change. */
export interface NotesPicks {
  own: boolean;
  others: string[];
}

/** Cloud's default: the own row picked, no other. */
export const NOTES_DEFAULT: NotesPicks = { own: true, others: [] };

function notesText(value: unknown): string {
  return typeof value === "string" ? value : "";
}

/** `/api/cloud-notes`' answer; null for a read that failed, was refused or isn't one. */
export function parseNotesChoices(result: ApiResult): NotesChoices | null {
  const data = result.status === 200 && isTable(result.data) ? result.data : null;
  if (data === null || data.state !== "up" || isTable(data.refused)) return null;
  const choices: NotesChoice[] = [];
  for (const row of Array.isArray(data.choices) ? data.choices : []) {
    if (!isTable(row) || notesText(row.name) === "") continue;
    choices.push({ name: notesText(row.name), label: notesText(row.label) || notesText(row.name), own: row.own === true,
                   pickable: row.pickable === true, reason: notesText(row.reason) });
  }
  const refused = notesText(data.place_refused);
  return { offered: data.offered === true, available: data.available === true, reason: notesText(data.reason),
           placeRefused: refused === "" ? null : refused, choices };
}

/** The read the Notes line makes for `pick`: `project=<key>` or `cwd=<folder>`, as a cloud
 * start names the place (`pickValues`); null for any other place, which gets no line. */
export function notesQuery(pick: Pick | null): string | null {
  if (pick === null) return null;
  const place = pickValues(pick);
  if (typeof place.project === "string" && place.project !== "") return `project=${encodeURIComponent(place.project)}`;
  if (typeof place.cwd === "string" && place.cwd !== "") return `cwd=${encodeURIComponent(place.cwd)}`;
  return null;
}

/** Whether `choice` shows picked: pickable, and the own row while `own` is picked or
 * another while its name is held. */
function picked(choice: NotesChoice, picks: NotesPicks): boolean {
  if (!choice.pickable) return false;
  return choice.own ? picks.own : picks.others.includes(choice.name);
}

/** The Notes face: the own row's label first if it is picked, then each other pick in the
 * answer's order; past two, the first two and `+N`. With nothing picked, `none`. */
export function notesFace(choices: NotesChoices, picks: NotesPicks): string {
  const own = choices.choices.filter((choice) => choice.own && picked(choice, picks));
  const others = choices.choices.filter((choice) => !choice.own && picked(choice, picks));
  const labels = [...own, ...others].map((choice) => choice.label);
  if (labels.length === 0) return NOTES_NONE;
  if (labels.length <= 2) return labels.join(", ");
  return `${labels.slice(0, 2).join(", ")} +${labels.length - 2}`;
}

/** One row of the Notes menu: the check, the label and its words; `dim` for a row that
 * can't be picked, whose words are cloud's reason. */
export interface NotesRow {
  name: string;
  label: string;
  own: boolean;
  checked: boolean;
  dim: boolean;
  words: string;
}

/** The Notes menu: one row per choice, in cloud's order. */
export function notesMenu(choices: NotesChoices, picks: NotesPicks): NotesRow[] {
  return choices.choices.map((choice) => ({
    name: choice.name, label: choice.label, own: choice.own, checked: picked(choice, picks), dim: !choice.pickable,
    words: !choice.pickable ? choice.reason : choice.own ? OWN_NOTES_WORDS : "",
  }));
}

/** The picks after a pickable row is clicked: the own row turns `own`, another its name. */
export function notesToggled(picks: NotesPicks, row: { name: string; own: boolean }): NotesPicks {
  if (row.own) return { ...picks, own: !picks.own };
  const others = picks.others.includes(row.name) ? picks.others.filter((name) => name !== row.name)
    : [...picks.others, row.name];
  return { ...picks, others };
}

/** The picks once the place changes: the own row picked again, since each place starts
 * with its own notes; other names held. */
export function notesMoved(picks: NotesPicks): NotesPicks {
  return { ...picks, own: true };
}

/** The picks a new answer keeps: each held name the answer lists pickable and not own;
 * every other name is let go. */
export function notesKept(choices: NotesChoices, picks: NotesPicks): NotesPicks {
  const others = picks.others.filter((name) => choices.choices.some(
    (choice) => choice.name === name && choice.pickable && !choice.own));
  return others.length === picks.others.length ? picks : { ...picks, others };
}

/** What a press sends of the notes: `notes`, the picked non-own names pickable in the
 * answer, in its order; `own_notes` false only for an own row listed, pickable and
 * unpicked. Nothing at cloud's default. */
export function notesSent(choices: NotesChoices, picks: NotesPicks): NotesSent {
  const sent: NotesSent = {};
  const notes = choices.choices.filter((choice) => !choice.own && picked(choice, picks)).map((choice) => choice.name);
  if (notes.length > 0) sent.notes = notes;
  if (choices.choices.some((choice) => choice.own && choice.pickable) && !picks.own) sent.own_notes = false;
  return sent;
}

/** A cloud line's tone, by its state: `done` plain, `skipped` and `not-checked` dim,
 * `warning` in the warning colour; a state cloud adds later is plain. */
function cloudTone(state: string): Line["tone"] {
  if (state === "skipped" || state === "not-checked") return "dim";
  return state === "warning" ? "warning" : "plain";
}

/** The words after a cloud session is ready, before its link. */
export function readyWords(project: string | null): string {
  return `Ready${project === null ? "" : ` for ${project}`}. Open it to start the session on claude.ai, where you pick its mode and send the task.`;
}

/**
 * Reads `/api/cloud-start`'s answer: every line cloud gave, in its order, as `moxi cloud
 * start` prints it (`<piece>: <text>`), then the link to open, or the refusal. The box
 * keeps its text, since the session starts only once its link is opened and the task sent
 * there. A link that is not https is not drawn.
 */
export function cloudStarted(result: ApiResult): Flight {
  const data = result.status === 200 && isTable(result.data) ? result.data : null;
  if (data === null) return ended([{ name: "failed", tone: "problem", text: `${CLOUD_FAILED}${unanswered(result)}` }]);
  const lines: Line[] = [];
  for (const row of Array.isArray(data.lines) ? data.lines : []) {
    if (!isTable(row)) continue;
    const piece = typeof row.piece === "string" ? row.piece : "";
    const text = typeof row.text === "string" ? row.text : "";
    lines.push({ name: "cloud", tone: cloudTone(typeof row.state === "string" ? row.state : ""),
                 text: piece === "" ? text : `${piece}: ${text}` });
  }
  const refused = data.refused;
  if (isTable(refused)) {
    const problem = typeof refused.problem === "string" ? refused.problem : "";
    const hint = typeof refused.hint === "string" ? refused.hint : "";
    const code = typeof refused.code === "string" ? refused.code : undefined;
    return ended([...lines, { name: "refused", tone: "problem", text: refusalWords({ code, problem, hint }) }]);
  }
  const link = typeof data.link === "string" && /^https:\/\//.test(data.link) ? data.link : null;
  if (link === null) {
    return ended([...lines, { name: "failed", tone: "problem", text: `${CLOUD_FAILED}cloud gave no link to open` }]);
  }
  const project = typeof data.project === "string" && data.project !== "" ? data.project : null;
  return ended([...lines, { name: "cloud-ready", tone: "plain", text: readyWords(project), link }]);
}
import { displayName } from "./harness-names.ts";
