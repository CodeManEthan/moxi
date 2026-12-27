// What comms' row on Home says, worked out with no DOM so the Node tests can read it: the
// answer of `/api/mail` read and checked, and the row's report for Home: its line and the
// count waiting as a figure. The formatter is passed in, so the tests read the same words
// in any zone and locale. The report holds names, counts and times, never a message's
// text.
//
// On the rows layout (the phone's Home, and a desk with no `tools` component) the report
// is the one line it always was (`mailLine`). On the desk layout (`isDesk`) it is
// `deskReport`: one item per name with mail that no running session holds, and one per
// ask to the operator that waits and that no module keeps the questions of
// (`/api/mail-state`'s `owed` with no `kept_by`); an ask whose questions a module keeps is
// counted there. A read that fails, or a daemon offline or in error, keeps the last good
// report with `unread`.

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

/** One thing on the desk that needs the user, as Home's row contract has it. */
export interface MailItem {
  key: string;
  title: string;
  words: string;
  detail?: string;
  href: string;
  noun: { one: string; many: string };
}

/** The row's report, as the `detail` of a `moxi-home-row` event. Its one figure is the
 * count of messages waiting. On the rows layout it sends no items, so its line is what
 * needs the user; on the desk it sends an item for each name and each ask counted. */
export interface MailLine {
  parts: Array<{ text: string; heavy?: boolean }>;
  time?: string;
  needs?: number;
  figures: Array<{ label: "waiting"; value: number }>;
  items?: MailItem[];
  unread?: true;
}

/** One ask to the operator that waits for the operator's reply: `/api/mail-state`'s `owed` entry
 * without its text, which never reaches Home. `kept_by` is the module that keeps its
 * questions, or null while comms alone counts it. */
export interface Owed {
  message_id: string;
  author: string;
  at: number;
  kept_by: string | null;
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

/** The words of a name's item. */
export function nameWords(count: number): string {
  return `${count === 1 ? "1 message" : `${count} messages`}, nobody runs this name`;
}

/** The words of an ask's item. */
export const ASK_WORDS = "waits for your reply";

/** Where comms' page opens a name's row, and an ask's box set to answer it. */
export const agentHref = (qualified: string): string => `/m/comms/agent/${encodeURIComponent(qualified)}`;
export const replyHref = (messageId: string): string => `/m/comms/reply/${messageId}`;

const isOwed = (data: any): boolean =>
  typeof data === "object" && data !== null && typeof data.message_id === "string"
  && /^\d+$/.test(data.message_id) && typeof data.author === "string" && data.author !== ""
  && typeof data.at === "number" && Number.isFinite(data.at);

/** `/api/mail-state`'s asks to the operator, oldest first, each without its text; null
 * when the answer isn't one, or says `state` other than `up`. */
export function parseOwed(data: unknown): Owed[] | null {
  if (typeof data !== "object" || data === null) return null;
  const { state, owed } = data as Record<string, any>;
  if (state !== "up" || !Array.isArray(owed)) return null;
  return owed.filter(isOwed)
    .map((one: any) => ({ message_id: one.message_id, author: one.author, at: one.at,
                          kept_by: typeof one.kept_by === "string" && one.kept_by !== "" ? one.kept_by : null }))
    .sort((a: Owed, b: Owed) => a.at - b.at);
}

/** Each author shown by the part before `@`, unless two of them share it. */
function shortNames(qualified: readonly string[]): Map<string, string> {
  const short = (one: string) => one.split("@")[0];
  const counts = new Map<string, number>();
  for (const one of new Set(qualified)) counts.set(short(one), (counts.get(short(one)) ?? 0) + 1);
  return new Map([...new Set(qualified)].map((one) => [one, counts.get(short(one)) === 1 ? short(one) : one]));
}

/**
 * The report on the desk, from the last good mail and asks; null with nothing to say.
 *
 * One item per name (`name/<qualified>`): its title the name, its words `3 messages,
 * nobody runs this name`, the time of its oldest message as its detail, and a link to its
 * row on comms' page. Then one per ask comms counts (`ask/<message id>`): its title the
 * asker's name, its words `waits for your reply`, when it asked as its detail, and a link
 * to the box set to answer it. The line is `mailLine`'s, or `1 ask waits for your reply`
 * with no mail. `needs` 20 while there is an item.
 */
export function deskReport(mail: Mail | null, owed: readonly Owed[] | null, now: number,
                           times: Times): MailLine | null {
  const waiting = mail !== null && mail.state === "up" ? mail.waiting : [];
  const counted = (owed ?? []).filter((one) => one.kept_by === null);
  const shown = shortNames(counted.map((one) => one.author));
  const items: MailItem[] = [
    ...waiting.map((one) => ({ key: `name/${one.qualified}`, title: one.name, words: nameWords(one.count),
                               detail: `since ${sinceWords(one.since, now, times)}`, href: agentHref(one.qualified),
                               noun: { one: "agent", many: "agents" } })),
    ...counted.map((one) => ({ key: `ask/${one.message_id}`, title: shown.get(one.author) ?? one.author,
                               words: ASK_WORDS, detail: `asked ${sinceWords(one.at, now, times)}`,
                               href: replyHref(one.message_id), noun: { one: "ask", many: "asks" } })),
  ];
  if (items.length === 0) return null;
  const line = mailLine(mail, now, times);
  if (line !== null) return { ...line, items };
  const asks = counted.length === 1 ? "1 ask waits for your reply" : `${counted.length} asks wait for your reply`;
  return { parts: [{ text: asks, heavy: true }], needs: WAITS, figures: [], items };
}

/** What the desk's row knows of its reads: the last good of each, and whether the last
 * read of either failed or found the daemon offline or in error. */
export interface DeskSeen {
  mail: Mail | null;
  owed: Owed[] | null;
  unread: boolean;
}

/** The desk's report with what couldn't be read said: `deskReport` of the last good
 * reads, with `unread` while the last read failed, `{parts: [], figures: [], unread: true}`
 * when there is nothing else to say. */
export function deskLine(seen: DeskSeen, now: number, times: Times): MailLine | null {
  const report = deskReport(seen.mail, seen.owed, now, times);
  if (!seen.unread) return report;
  return { ...(report ?? { parts: [], figures: [] }), unread: true };
}

/** Whether Home is the desk layout, from the value of ui's topic `modules`: a present module
 * declares a component with `home_as` `tools`. */
export function isDesk(value: unknown): boolean {
  const object = (data: unknown): data is Record<string, any> =>
    typeof data === "object" && data !== null && !Array.isArray(data);
  const modules = object(value) ? value.modules : null;
  if (!Array.isArray(modules)) return false;
  return modules.some((one) => object(one) && one.state === "present" && Array.isArray(one.components)
    && one.components.some((comp: unknown) => object(comp) && comp.home_as === "tools"));
}
