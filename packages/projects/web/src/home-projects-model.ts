// Home's Projects row, worked out with no DOM so the Node tests can drive it: parsing
// launcher's optional `/api/running` and `/api/launches` answers, ordering projects by
// last activity (running now first, then newest launch or project time), formatting each
// tile's subtitle truthfully (`N running`, `last used <date>`, `changed <date>` or
// `added <date>`) through ui's shared time formatter, putting the pinned projects first,
// measuring how many tiles fit one row at the column's width, and building the link that
// opens a project on the Projects page.

import type { Times } from "/m/ui/client.js";

import { addressPath, routeOf } from "./address.ts";
import { byKey } from "./list-model.ts";

/** Least tile width on Home's Projects row, in px. */
export const TILE_MIN_PX = 220;
/** Gap between tiles in the row, in px. */
export const TILE_GAP_PX = 10;
/** Tiles drawn before the row's width has been measured. */
export const DEFAULT_TILES = 4;
/** Largest column count the row lays out. */
export const MAX_TILES = 6;

/** Launcher's running launches route, read optionally when launcher is installed. */
export const RUNNING_PATH = "api/running";
/** Launcher's launch log route (one page at its max limit), read optionally on desktop. */
export const LAUNCHES_PATH = "api/launches?limit=200";

/** Running count and newest live timestamp for one project from `/api/running`. */
export interface RunningActivity {
  running: number;
  lastUsed: string | null;
}

/** One project handed to the Projects row model. `lastUsed`, `updated` and `running` are
 * optional fields supplied when an activity source gives them; without them `created`
 * stands alone. */
export interface ProjectEntry {
  key: string;
  /** UTC ISO 8601 time from projects' store. */
  created: string;
  /** Optional last-modified time from projects' store, UTC ISO 8601. */
  updated?: string | null;
  /** Optional activity time (e.g. newest launch), UTC ISO 8601. */
  lastUsed?: string | null;
  /** Optional count of sessions running in this project now. */
  running?: number;
}

/** One tile in Home's Projects row. */
export interface ProjectTile {
  key: string;
  /** Route handed to `navigate("projects", route)`: `open/<encoded-key>`. */
  route: string;
  /** Full shell path for `<a href>`: `/m/projects/open/<encoded-key>`. */
  href: string;
  /** Subtitle at the tile's right: `2 running`, `last used Dec 19`, `changed Dec 20`,
   * `added Dec 1`, or `""`. */
  meta: string;
  running: number;
  /** Epoch seconds of the newest activity time used for sorting, or null. */
  epoch: number | null;
}

/** What Home's Projects row draws for a list of projects at width `widthPx`. */
export interface HomeProjectsView {
  total: number;
  columns: number;
  tiles: ProjectTile[];
  allLabel: string;
}

type Obj = Record<string, unknown>;
const isObj = (value: unknown): value is Obj =>
  typeof value === "object" && value !== null && !Array.isArray(value);

/** How many tiles fit one row at `widthPx` px (at least 1, at most `MAX_TILES`). */
export function tilesThatFit(widthPx: number): number {
  if (!Number.isFinite(widthPx) || widthPx <= 0) return DEFAULT_TILES;
  const fit = Math.floor((widthPx + TILE_GAP_PX) / (TILE_MIN_PX + TILE_GAP_PX));
  return Math.max(1, Math.min(MAX_TILES, fit));
}

/** Parses an ISO timestamp into epoch seconds, or null when unparseable. */
function parseEpoch(text: string | null | undefined): number | null {
  if (typeof text !== "string" || text.trim() === "") return null;
  const ms = Date.parse(text);
  return Number.isFinite(ms) ? ms / 1000 : null;
}

/** Picks the newer of two ISO timestamps (keeping the first on ties), or null when neither
 * parses. */
function newerIso(a: string | null | undefined, b: string | null | undefined): string | null {
  const ea = parseEpoch(a);
  const eb = parseEpoch(b);
  if (ea !== null && eb !== null) return eb > ea ? (b as string) : (a as string);
  if (ea !== null) return a as string;
  if (eb !== null) return b as string;
  return null;
}

/** Parses launcher's `/api/running` answer into per-project running counts and newest
 * live activity times, keyed by lower-cased project key; null when the answer is not up
 * or not of the route's shape. */
export function parseLauncherRunning(data: unknown): Map<string, RunningActivity> | null {
  if (!isObj(data) || data.state !== "up" || !Array.isArray(data.sessions)) return null;
  const byProject = new Map<string, RunningActivity>();
  for (const item of data.sessions) {
    if (!isObj(item) || !isObj(item.where)) continue;
    const rawKey = item.where.project_key;
    if (typeof rawKey !== "string" || rawKey.trim() === "") continue;
    const key = rawKey.toLowerCase();
    const activityAt = isObj(item.activity) && typeof item.activity.at === "string"
      ? item.activity.at : null;
    const startedAt = typeof item.started_at === "string" ? item.started_at : null;
    const moment = newerIso(activityAt, startedAt);
    const prev = byProject.get(key);
    if (prev === undefined) {
      byProject.set(key, { running: 1, lastUsed: moment });
    } else {
      byProject.set(key, { running: prev.running + 1, lastUsed: newerIso(prev.lastUsed, moment) });
    }
  }
  return byProject;
}

/** Parses launcher's `/api/launches` answer into each project's newest non-failed launch
 * time, keyed by lower-cased project key; null when the answer is not up or not of the
 * route's shape. */
export function parseLauncherLaunches(data: unknown): Map<string, string> | null {
  if (!isObj(data) || data.state !== "up" || !Array.isArray(data.launches)) return null;
  const byProject = new Map<string, string>();
  for (const row of data.launches) {
    if (!isObj(row)) continue;
    if (row.state === "failed") continue;
    const rawKey = row.project_key;
    const createdAt = row.created_at;
    if (typeof rawKey !== "string" || rawKey.trim() === "" || typeof createdAt !== "string") continue;
    if (parseEpoch(createdAt) === null) continue;
    const key = rawKey.toLowerCase();
    const best = newerIso(byProject.get(key), createdAt);
    if (best !== null) byProject.set(key, best);
  }
  return byProject;
}

/** Joins optional launcher running and launch-log maps onto `projects` by case-insensitive
 * key, returning a new array without mutating `projects`. */
export function withLauncherActivity(
  projects: readonly ProjectEntry[],
  running: ReadonlyMap<string, RunningActivity> | null,
  launches: ReadonlyMap<string, string> | null,
): ProjectEntry[] {
  if (running === null && launches === null) return [...projects];
  return projects.map((entry) => {
    const key = entry.key.toLowerCase();
    const run = running?.get(key);
    const launchedAt = launches?.get(key) ?? null;
    const lastUsed = newerIso(newerIso(run?.lastUsed, launchedAt), entry.lastUsed);
    const count = run?.running ?? entry.running;
    return {
      ...entry,
      ...(lastUsed !== null ? { lastUsed } : {}),
      ...(count !== undefined ? { running: count } : {}),
    };
  });
}

/** The newer of a project's optional `lastUsed`, optional `updated` and its own `created`,
 * as epoch seconds, or null when none parses. */
export function newestActivity(entry: ProjectEntry): number | null {
  const epochs = [parseEpoch(entry.lastUsed), parseEpoch(entry.updated), parseEpoch(entry.created)]
    .filter((value): value is number => value !== null);
  return epochs.length > 0 ? Math.max(...epochs) : null;
}

/** `All N projects` (or `All 1 project`). */
export function allProjectsLabel(total: number): string {
  return `All ${total} ${total === 1 ? "project" : "projects"}`;
}

/** Orders `projects` by running sessions first (counting as now), then newest activity,
 * then key, and builds each tile's link and truthful subtitle. */
export function projectTiles(projects: readonly ProjectEntry[],
                             { now, times }: { now: number; times: Times }): ProjectTile[] {
  const tiles: ProjectTile[] = projects.map((entry) => {
    const running = typeof entry.running === "number" && entry.running > 0 ? Math.floor(entry.running) : 0;
    const usedEpoch = parseEpoch(entry.lastUsed);
    const updatedEpoch = parseEpoch(entry.updated);
    const createdEpoch = parseEpoch(entry.created);
    const ownEpoch = updatedEpoch !== null && createdEpoch !== null
      ? Math.max(updatedEpoch, createdEpoch) : (updatedEpoch ?? createdEpoch);
    const epoch = newestActivity(entry);
    let meta = "";
    if (running > 0) {
      meta = `${running} running`;
    } else if (usedEpoch !== null && (ownEpoch === null || usedEpoch >= ownEpoch)) {
      meta = `last used ${times.date(usedEpoch, { now })}`;
    } else if (ownEpoch !== null) {
      const changed = updatedEpoch !== null
        && (createdEpoch === null || (updatedEpoch > createdEpoch && times.day(updatedEpoch) !== times.day(createdEpoch)));
      meta = changed
        ? `changed ${times.date(updatedEpoch, { now })}`
        : `added ${times.date(createdEpoch as number, { now })}`;
    }
    const address = { piece: "open" as const, key: entry.key };
    return {
      key: entry.key,
      route: routeOf(address),
      href: addressPath(address),
      meta,
      running,
      epoch,
    };
  });
  tiles.sort((a, b) => {
    if (a.running !== b.running) return b.running - a.running;
    if (a.epoch !== null && b.epoch !== null && a.epoch !== b.epoch) return b.epoch - a.epoch;
    if ((a.epoch === null) !== (b.epoch === null)) return a.epoch === null ? 1 : -1;
    return byKey(a.key, b.key);
  });
  return tiles;
}

/** The kind of a project's pin among the shell's pins; its key and label are the project's
 * key. */
export const PIN_KIND = "project";

/** A pin as the row reads it: its kind and key. */
export interface PinOf {
  kind: string;
  key: string;
}

/** `tiles` with the pinned projects first, in the pins' order, then the rest in the order
 * given. A pin of a project `tiles` doesn't hold is passed over; a key is compared as it
 * is written. */
export function pinnedFirst(tiles: readonly ProjectTile[], pins: readonly PinOf[]): ProjectTile[] {
  const byKey = new Map(tiles.map((tile) => [tile.key, tile]));
  const keys = [...new Set(pins.filter((one) => one.kind === PIN_KIND).map((one) => one.key))];
  const first = keys.flatMap((key) => {
    const tile = byKey.get(key);
    return tile === undefined ? [] : [tile];
  });
  const taken = new Set(first);
  return [...first, ...tiles.filter((tile) => !taken.has(tile))];
}

/** Home's Projects row for `projects` at column width `widthPx`: the pinned projects
 * (`pins`) first, then the rest as `projectTiles` orders them, as many as fit. */
export function homeProjectsView(projects: readonly ProjectEntry[], widthPx: number,
                                 options: { now: number; times: Times }, pins: readonly PinOf[] = []): HomeProjectsView {
  const columns = tilesThatFit(widthPx);
  const ordered = pinnedFirst(projectTiles(projects, options), pins);
  return {
    total: projects.length,
    columns,
    tiles: ordered.slice(0, columns),
    allLabel: allProjectsLabel(projects.length),
  };
}
