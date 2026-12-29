// The shell draws this data. The tile uses the current local day, and the feed
// receives a separate list of ends so it can show the last 24 hours across midnight.

import type { Times } from "/m/ui/client.js";

import type { Launches, QueueJobs } from "./feed.ts";
import { LIST_ADDRESS } from "./launch-address.ts";
import { placeHref, sessionLink } from "./queue-model.ts";
import { folderOf, titledName, whereText } from "./running-model.ts";
import { QUEUE_HREF } from "./tools-model.ts";

export const DAY_MS = 24 * 60 * 60 * 1000;

interface End {
  at: string;
  harness: string;
  name: string;
  request_id: string;
  session_id: string;
}

export interface Ends {
  count: number;
  items: End[];
}

interface Tile {
  key: string;
  label: string;
  count: number | null;
  words: string;
  opens: string;
}

interface Item {
  key: string;
  at: string;
  kind: "launch" | "job" | "ended";
  title: string;
  words: string;
  href: string;
  harness?: string;
}

export interface PanelFeed {
  tiles: Tile[];
  items: Item[];
}

const object = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);

function isEnd(value: unknown): value is End {
  return object(value) && typeof value.at === "string" && Number.isFinite(Date.parse(value.at))
    && typeof value.harness === "string" && typeof value.name === "string"
    && typeof value.request_id === "string" && typeof value.session_id === "string";
}

export function parseEnds(data: unknown): Ends | null {
  if (!object(data)) return null;
  const { count, items } = data;
  if (typeof count !== "number" || !Number.isSafeInteger(count) || !Array.isArray(items)
      || items.length > count || items.length > 100 || !items.every(isEnd)) return null;
  return { count, items };
}

/** The first millisecond of today and of the next day in the shell's shown zone.
 * Searching by the date handles changes in the UTC offset, including a skipped midnight. */
export function dayWindow(nowMs: number, times: Pick<Times, "day">): { sinceMs: number; nextMs: number } {
  const today = times.day(nowMs / 1000);
  function boundary(beforeMs: number, afterMs: number, reached: (day: string) => boolean): number {
    while (afterMs - beforeMs > 1) {
      const midMs = beforeMs + Math.floor((afterMs - beforeMs) / 2);
      if (reached(times.day(midMs / 1000))) afterMs = midMs;
      else beforeMs = midMs;
    }
    return afterMs;
  }
  // Two days bracket either side even on the day a zone changes its clocks.
  return {
    sinceMs: boundary(nowMs - 2 * DAY_MS, nowMs, (day) => day >= today),
    nextMs: boundary(nowMs, nowMs + 2 * DAY_MS, (day) => day > today),
  };
}

function href(row: Parameters<typeof sessionLink>[0], sessions: boolean, fallback: string): string {
  const place = sessionLink(row, sessions);
  return place === null ? fallback : placeHref(place);
}

/** `today` is undefined while loading and null when the read failed. */
export function panelFeed(today: Ends | null | undefined, recent: Ends | null,
                          launches: Launches | null, queue: QueueJobs | null,
                          sessions: boolean, times: Times): PanelFeed {
  const list = `/m/ui/${LIST_ADDRESS}`;
  const tiles = [{
    key: "ended",
    label: "Ended today",
    count: today?.count ?? null,
    words: today === null ? "Count unavailable" : today?.count === 1 ? "session" : "sessions",
    opens: sessions ? "/m/sessions/" : list,
  }];
  const items: Item[] = [];
  const launchRows = launches?.state === "up" ? launches.launches : [];
  const byRequest = new Map(launchRows.map((row) => [row.request_id, row]));
  for (const row of launchRows) {
    const folder = folderOf(row.cwd);
    items.push({
      key: `launch/${row.request_id}`, at: row.created_at, kind: "launch",
      title: titledName(row.title ?? null, undefined, {
        name: row.name, identity: row.identity, folder, started_at: row.created_at,
      }, times),
      words: whereText({ target: row.target, slot: row.slot, project_key: null, folder }),
      href: href(row, sessions, list), harness: row.harness,
    });
  }
  for (const row of queue?.state === "up" ? queue.jobs : []) {
    const launch = row.request_id ? byRequest.get(row.request_id) : undefined;
    items.push({
      key: `job/${row.seq}`, at: row.since ?? row.updated_at, kind: "job",
      title: row.work, words: row.state,
      href: href({
        request_id: row.request_id,
        session_id: row.session_id ?? launch?.session_id ?? null,
        harness: row.run_harness ?? launch?.harness ?? row.harness,
      }, sessions, QUEUE_HREF),
    });
  }
  for (const row of recent?.items ?? []) {
    items.push({
      key: `ended/${row.session_id}`, at: row.at, kind: "ended", title: row.name,
      words: "ended", href: href(row, sessions, list),
    });
  }
  return { tiles, items };
}
