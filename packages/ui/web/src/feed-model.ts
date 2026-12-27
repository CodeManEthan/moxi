// The right side panel's tiles and feed, worked out with no DOM. A right section sends
// `moxi-panel-feed` with `{tiles, items}` (`readFeed`); the shell keeps each module's last
// one and draws the tiles over one feed in time order, newest first.
//
// The feed holds the items of the last `DAY_MS`, at most `FEED_MAX`. `All` is every item,
// `Live` the kinds of `LIVE_KINDS`, and `Needs you` the needs list Home counts
// (`home-count-model.ts`), in Home's order. Items of one module and one kind whose times
// fall in the same minute fold into one line once there are `FOLD_FROM` of them.

import { nounWords, unreadWords } from "./home-count-model.ts";
import type { Count } from "./home-count-model.ts";
import type { RowItem } from "./home-model.ts";
import type { FeedFilter } from "./panel-model.ts";

/** The kinds of item a module may send. */
export const KINDS = ["question", "decision", "ask", "build", "landing", "job", "launch", "ended"] as const;
export type FeedKind = (typeof KINDS)[number];

/** The kinds the `Live` filter shows. */
export const LIVE_KINDS: readonly FeedKind[] = ["build", "landing", "job", "launch"];

/** How far back the feed reaches. */
export const DAY_MS = 24 * 60 * 60 * 1000;
/** The most items the feed holds. */
export const FEED_MAX = 100;
/** How many items of one module and kind in one minute fold into one line. */
export const FOLD_FROM = 3;

/** The word for many of each kind, which a folded line counts them in. */
const MANY: Record<FeedKind, string> = {
  question: "questions", decision: "decisions", ask: "asks", build: "builds", landing: "landings",
  job: "jobs", launch: "launches", ended: "sessions",
};

/** One count tile over the feed. */
export interface Tile {
  key: string;
  label: string;
  /** Null while there is no figure yet. */
  count: number | null;
  words: string;
  /** A filter the click shows, or a shell path it opens; "" for neither. */
  opens: string;
  /** Whether its figure is amber: the Waiting tile above 0. */
  waits: boolean;
}

/** One item of the feed, as read. */
export interface FeedItem {
  /** `<module>:<key>`, unique in the feed. */
  key: string;
  module: string;
  at: string;
  /** `at` in ms since the epoch. */
  ms: number;
  kind: FeedKind;
  title: string;
  words: string;
  href: string | null;
  harness: string | null;
}

/** One module's tiles and items. */
export interface Feed {
  tile: Tile | null;
  /** Whether the detail carried a `tiles` list, which replaces the module's tile. */
  tiled: boolean;
  items: FeedItem[];
}

/** The most items kept of one module, newest first. */
export const KEPT_MAX = 500;

/** One line the feed draws: an item, or a folded run of one module's kind in one minute. */
export type Line =
  | { fold: false; item: FeedItem }
  | { fold: true; key: string; kind: FeedKind; words: string; items: FeedItem[] };

function oneLine(value: unknown): value is string {
  return typeof value === "string" && value.trim() !== "" && !/[\r\n]/.test(value);
}

/** A shell path, or an http(s) address; else null. */
export function feedLink(value: unknown): string | null {
  if (typeof value !== "string" || value === "") return null;
  if (value.startsWith("/") && !value.startsWith("//")) return value;
  return /^https?:\/\//.test(value) ? value : null;
}

function readTile(module: string, value: unknown): Tile | null {
  if (typeof value !== "object" || value === null) return null;
  const raw = value as Record<string, unknown>;
  if (!oneLine(raw.key) || !oneLine(raw.label)) return null;
  const count = typeof raw.count === "number" && Number.isFinite(raw.count) && raw.count >= 0
    ? Math.floor(raw.count) : null;
  const opens = raw.opens === "needs" || raw.opens === "live" || raw.opens === "all"
    ? raw.opens : feedLink(raw.opens) ?? "";
  return { key: `${module}:${raw.key}`, label: raw.label, count, words: oneLine(raw.words) ? raw.words : "", opens,
           waits: false };
}

/**
 * A module's `moxi-panel-feed` detail, `{tiles, items}`. Null when it is not an object.
 * Its first good tile is its one tile. An item needs a `key`, an `at` a date reads, a kind
 * of `KINDS` and a one-line `title`; a later item with an item's key replaces it, here and
 * in what the module sent before (`mergeFeed`).
 */
export function readFeed(module: string, detail: unknown): Feed | null {
  if (typeof detail !== "object" || detail === null) return null;
  const raw = detail as Record<string, unknown>;
  const tiles = Array.isArray(raw.tiles) ? raw.tiles : [];
  let tile: Tile | null = null;
  for (const one of tiles) {
    tile = readTile(module, one);
    if (tile !== null) break;
  }
  const items = new Map<string, FeedItem>();
  for (const one of Array.isArray(raw.items) ? raw.items : []) {
    if (typeof one !== "object" || one === null) continue;
    const item = one as Record<string, unknown>;
    if (!oneLine(item.key) || typeof item.at !== "string" || !oneLine(item.title)) continue;
    if (!(KINDS as readonly unknown[]).includes(item.kind)) continue;
    const ms = Date.parse(item.at);
    if (!Number.isFinite(ms)) continue;
    const key = `${module}:${item.key}`;
    items.delete(key);
    items.set(key, {
      key, module, at: item.at, ms, kind: item.kind as FeedKind, title: item.title,
      words: typeof item.words === "string" ? item.words : "", href: feedLink(item.href),
      harness: oneLine(item.harness) ? item.harness : null,
    });
  }
  return { tile, tiled: Array.isArray(raw.tiles), items: [...items.values()] };
}

/**
 * A module's feed after it sent `next`: its items gain the new ones, a new item replacing
 * the one of its key, and keep the newest `KEPT_MAX`; a `tiles` list replaces the tile.
 */
export function mergeFeed(prev: Feed | null, next: Feed): Feed {
  if (prev === null) return next;
  const items = new Map(prev.items.map((item) => [item.key, item]));
  for (const item of next.items) {
    items.delete(item.key);
    items.set(item.key, item);
  }
  const kept = [...items.values()].sort((a, b) => b.ms - a.ms).slice(0, KEPT_MAX);
  return { tile: next.tiled ? next.tile : prev.tile, tiled: prev.tiled || next.tiled, items: kept };
}

/** Every module's items of the last `DAY_MS` before `nowMs`, newest first, at most
 * `FEED_MAX`. Items of one time keep the modules' order given, then their own. */
export function feedItems(feeds: readonly Feed[], nowMs: number): FeedItem[] {
  const all = feeds.flatMap((feed) => feed.items).map((item, at) => ({ item, at }))
    .filter(({ item }) => item.ms >= nowMs - DAY_MS);
  all.sort((a, b) => b.item.ms - a.item.ms || a.at - b.at);
  return all.slice(0, FEED_MAX).map(({ item }) => item);
}

/** The items a filter shows: `live` its kinds, `all` every one. `needs` is not a list of
 * events, so it shows none of them. */
export function filtered(items: readonly FeedItem[], filter: FeedFilter): FeedItem[] {
  if (filter === "all") return [...items];
  if (filter === "live") return items.filter((item) => LIVE_KINDS.includes(item.kind));
  return [];
}

/** The minute an item falls in. */
function minuteOf(ms: number): number {
  return Math.floor(ms / 60_000);
}

/**
 * The lines of `items`, newest first: a run of `FOLD_FROM` or more items of one module and
 * kind in one minute is one folded line, `30 jobs started` (the words they share, if
 * they share them), unless its key is in `unfolded`. Its key is the first item's.
 */
export function foldLines(items: readonly FeedItem[], unfolded: ReadonlySet<string> = new Set()): Line[] {
  const runs = new Map<string, FeedItem[]>();
  for (const item of items) {
    const run = `${item.module} ${item.kind} ${minuteOf(item.ms)}`;
    runs.set(run, [...(runs.get(run) ?? []), item]);
  }
  const lines: Line[] = [];
  const done = new Set<string>();
  for (const item of items) {
    const run = `${item.module} ${item.kind} ${minuteOf(item.ms)}`;
    const members = runs.get(run) ?? [item];
    const key = `fold:${members[0].key}`;
    if (members.length < FOLD_FROM || unfolded.has(key)) {
      lines.push({ fold: false, item });
      continue;
    }
    if (done.has(run)) continue;
    done.add(run);
    const shared = members.every((one) => one.words === members[0].words) ? members[0].words.trim() : "";
    lines.push({ fold: true, key, kind: item.kind, items: members,
                 words: `${members.length} ${MANY[item.kind]}${shared === "" ? "" : ` ${shared}`}` });
  }
  return lines;
}

/** The items of `items` that arrived on top of `shown`: newer than its newest, and not in
 * it. What waits behind `N new` while the list is scrolled away from its top. */
export function arrivals(shown: readonly FeedItem[], items: readonly FeedItem[]): FeedItem[] {
  const keys = new Set(shown.map((item) => item.key));
  const top = shown.length === 0 ? -Infinity : Math.max(...shown.map((item) => item.ms));
  return items.filter((item) => !keys.has(item.key) && item.ms > top);
}

/** The Waiting on you tile from the needs list: blank until a sender has reported, then
 * the list's length, 0 included; its parts by `noun`, and what could not be read. */
export function waitingTile(count: Count, heard: boolean): Tile {
  const words = [nounWords(count), unreadWords(count.unread)].filter((part) => part !== "").join(" · ");
  return { key: "ui:needs", label: "Waiting on you", count: heard ? count.needs : null, words, opens: "needs",
           waits: heard && count.needs > 0 };
}

/** The needs list's items, in Home's order: by sender, then each sender's own order. */
export function needsItems(count: Count): RowItem[] {
  return count.groups.flatMap((group) => group.items);
}

/** The line under an empty feed. */
export function emptyWords(filter: FeedFilter): string {
  if (filter === "needs") return "Nothing needs you.";
  if (filter === "live") return "Nothing is running.";
  return "Nothing has happened in the last day.";
}
