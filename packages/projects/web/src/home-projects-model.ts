// Home's Projects row, worked out with no DOM so the Node tests can drive it: ordering
// projects by last activity, formatting each tile's subtitle through ui's shared time
// formatter, measuring how many tiles fit one row at the column's width, and building the
// link that opens a project on the Projects page.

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

/** One project handed to the Projects row model. `lastUsed` and `running` are optional
 * fields supplied when an activity source gives them; without them `created` stands alone. */
export interface ProjectEntry {
  key: string;
  /** UTC ISO 8601 time from projects' store. */
  created: string;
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
  /** Subtitle at the tile's right: `2 running`, `last used Dec 19`, or `""`. */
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

/** The newer of a project's optional `lastUsed` and its own `created`, as epoch seconds,
 * or null when neither parses. */
export function newestActivity(entry: ProjectEntry): number | null {
  const fromLog = parseEpoch(entry.lastUsed);
  const fromOwn = parseEpoch(entry.created);
  if (fromLog !== null && fromOwn !== null) return Math.max(fromLog, fromOwn);
  return fromLog ?? fromOwn;
}

/** `All N projects` (or `All 1 project`). */
export function allProjectsLabel(total: number): string {
  return `All ${total} ${total === 1 ? "project" : "projects"}`;
}

/** Orders `projects` by running sessions first, then newest activity, then key, and builds
 * each tile's link and subtitle. */
export function projectTiles(projects: readonly ProjectEntry[],
                             { now, times }: { now: number; times: Times }): ProjectTile[] {
  const tiles: ProjectTile[] = projects.map((entry) => {
    const running = typeof entry.running === "number" && entry.running > 0 ? Math.floor(entry.running) : 0;
    const epoch = newestActivity(entry);
    const meta = running > 0 ? `${running} running`
      : epoch !== null ? `last used ${times.date(epoch, { now })}` : "";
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

/** Home's Projects row for `projects` at column width `widthPx`. */
export function homeProjectsView(projects: readonly ProjectEntry[], widthPx: number,
                                 options: { now: number; times: Times }): HomeProjectsView {
  const columns = tilesThatFit(widthPx);
  const ordered = projectTiles(projects, options);
  return {
    total: projects.length,
    columns,
    tiles: ordered.slice(0, columns),
    allLabel: allProjectsLabel(projects.length),
  };
}
