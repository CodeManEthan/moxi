// What comms' row on Home says, worked out with no DOM so the Node tests can read it: the
// answer of `/api/mail` read and checked, and the row's report for Home: its line and the
// count waiting as a figure. The formatter is passed in, so the tests read the same words
// in any zone and locale. The report holds names, a count and a time, never a message's
// text.

/** One name with mail waiting that no live session holds; `since` is the oldest
 * message's time, in epoch seconds. */
export interface MailName {
  qualified: string;
  name: string;
  count: number;
  since: number;
}

/** The answer of `/api/mail`: `state` is `up`, `offline` or `error`; `waiting` is oldest
 * `since` first. */
export interface Mail {
  state: string;
  waiting: MailName[];
}

/** The row's report, as the `detail` of a `moxi-home-row` event. Its one figure is the
 * count of messages waiting; it sends no items, so its line is what needs the user. */
export interface MailLine {
  parts: Array<{ text: string; heavy?: boolean }>;
  time?: string;
  needs?: number;
  figures: Array<{ label: "waiting"; value: number }>;
}

import type { Times } from "/m/ui/client.js";

/** On Home's needs scale: something waits for the user. */
export const WAITS = 20;
/** The most names the row spells out; past it, the first two and how many more. */
export const NAMED = 3;

const isName = (data: any): data is MailName =>
  typeof data === "object" && data !== null && typeof data.qualified === "string"
  && typeof data.name === "string" && data.name !== ""
  && Number.isInteger(data.count) && data.count > 0
  && typeof data.since === "number" && Number.isFinite(data.since);

/** The answer as the route sends it, else null. A name the row cannot say is left out. */
export function parseMail(data: unknown): Mail | null {
  if (typeof data !== "object" || data === null) return null;
  const { state, waiting } = data as Record<string, any>;
  if (typeof state !== "string" || !Array.isArray(waiting)) return null;
  return { state, waiting: waiting.filter(isName).sort((a: MailName, b: MailName) => a.since - b.since) };
}

/** `a`, `a and b`, `a, b and c`, then `a, b and n more` past three names. */
export function namesWords(names: string[]): string {
  if (names.length <= 1) return names.join("");
  if (names.length > NAMED) return `${names.slice(0, NAMED - 1).join(", ")} and ${names.length - NAMED + 1} more`;
  return `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
}

/** When the oldest message came, against the day of `now`: `14:02` today, its weekday
 * within six days either side (`Wed 14:02`, `yesterday 14:02`), else its date. */
export function sinceWords(at: number, now: number, times: Times): string {
  return times.near(at, { now, words: true });
}

/**
 * The Comms row's line; null when nothing waits, and when the daemon is offline or
 * answered with an error, which Health reports.
 *
 * `3 messages waiting` (heavy) then ` · curator and scout aren't running`, with `since
 * 14:02`, the oldest message's time, at the right; the row needs the user (20), and its
 * figure `waiting` counts the messages.
 */
export function mailLine(value: Mail | null, now: number, times: Times): MailLine | null {
  if (value === null || value.state !== "up" || value.waiting.length === 0) return null;
  const count = value.waiting.reduce((sum, name) => sum + name.count, 0);
  const names = value.waiting.map((name) => name.name);
  const oldest = Math.min(...value.waiting.map((name) => name.since));
  return {
    parts: [{ text: count === 1 ? "1 message waiting" : `${count} messages waiting`, heavy: true },
            { text: ` · ${namesWords(names)} ${names.length === 1 ? "isn't" : "aren't"} running` }],
    time: `since ${sinceWords(oldest, now, times)}`,
    needs: WAITS,
    figures: [{ label: "waiting", value: count }],
  };
}
