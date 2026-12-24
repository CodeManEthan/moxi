// The count line at the top of the desk's Home and the list its button opens, worked out
// with no DOM and none of Home's own state, so the tests, and any other view that counts
// what needs the user, read the same numbers from the same reports.
//
// The number is the count of the items read at a `needs` above 0 and under `FAILING_FROM`
// from the senders' reports, and the list is those items, grouped by sender: the two are
// one list. A report at those `needs` with no items gives one item made from its line. A
// report at `FAILING_FROM` up to `NOTES_FROM` gives the line's failing words instead, and
// what is at `NOTES_FROM` or more goes to its harness, never to the count.

import { NOTES_FROM } from "./home-model.ts";
import type { RowAlso, RowItem, RowReport } from "./home-model.ts";

/** The lowest `needs` of a report whose line is failing words, not counted items. */
export const FAILING_FROM = 30;

/** How many items of one group the list shows before `Show N more`. */
export const GROUP_SHOWN = 10;

/** One row or section component on the desk, and what it last reported. */
export interface Sender {
  /** `<module>.<name>`. */
  key: string;
  /** Its title, which names its group and says what could not be read. */
  title: string;
  order: number;
  /** Its module's page, where its group and its line's item link; null for none. */
  page: string | null;
  /** Whether it is a component of the `tools` section, whose figures are the running
   * sessions and the jobs. */
  tools: boolean;
  /** Whether it is a section's component, which stands on the page already: its failing
   * words lead to its module's page and never open it under the line. */
  section: boolean;
  /** Its script did not load, or the shell refused it. */
  failed: boolean;
  report: RowReport | null;
}

/** The counted items of one sender. */
export interface CountGroup {
  key: string;
  title: string;
  page: string | null;
  items: RowItem[];
}

/** A sender's failing words. */
export interface Failing {
  key: string;
  words: string;
  /** Whether its component opens in place, under the count line. */
  opens: boolean;
  page: string | null;
}

/** Everything the count line and its list say. */
export interface Count {
  /** The sum of the `tools` count figures that name a harness. */
  running: number;
  /** The `tools` figures that name no harness, in words: `2 jobs running, 110 waiting`;
   * "" for none. */
  jobs: string;
  /** The number of counted items, which is every group's items. */
  needs: number;
  /** By sender `order`, then sender place; only senders with an item. */
  groups: CountGroup[];
  failing: Failing[];
  /** The `also` line of every report that sends one, in sender order. */
  also: RowAlso[];
  /** The titles of the senders that could not be read: failed, or a report with `unread`. */
  unread: string[];
}

/** A report's line, as one string. */
function lineText(report: RowReport): string {
  return report.parts.map((part) => part.text).join("").trim();
}

/** Whether `needs` is counted. */
function counted(needs: number): boolean {
  return needs > 0 && needs < FAILING_FROM;
}

/** Whether a report at `needs` gives the line failing words. */
export function failingAt(needs: number): boolean {
  return needs >= FAILING_FROM && needs < NOTES_FROM;
}

/** The items a report gives the count: its own at a counted `needs`, or with none at all,
 * one made from its line while the report's `needs` is counted. */
export function countedItems(sender: Sender): RowItem[] {
  const report = sender.report;
  if (report === null) return [];
  if (report.items.length > 0) return report.items.filter((item) => counted(item.needs));
  if (!counted(report.needs)) return [];
  const words = lineText(report);
  if (words === "") return [];
  return [{ key: "line", title: sender.title, words, needs: report.needs, harness: null, harness_label: null,
            model: null, detail: null, href: sender.page }];
}

/** A report's failing words: its heavy parts, or its whole line when no part is heavy. */
function failingWords(report: RowReport): string {
  const heavy = report.parts.filter((part) => part.heavy);
  return (heavy.length > 0 ? heavy.map((part) => part.text).join(" ").trim() : lineText(report));
}

/** Works out the count line from `senders`, given in their fixed places. */
export function countOf(senders: readonly Sender[]): Count {
  const ranked = senders.map((sender, at) => ({ sender, at }))
    .sort((a, b) => a.sender.order - b.sender.order || a.at - b.at)
    .map((item) => item.sender);
  let running = 0;
  const jobs: string[] = [];
  const groups: CountGroup[] = [];
  const failing: Failing[] = [];
  const also: RowAlso[] = [];
  const unread: string[] = [];
  for (const sender of ranked) {
    const report = sender.report;
    if (sender.failed || report?.unread) unread.push(sender.title);
    if (report === null) continue;
    if (sender.tools) {
      for (const figure of report.figures) {
        if (figure.max !== null) continue;
        if (figure.harness !== null) running += figure.value;
        else if (figure.value !== 0) jobs.push(`${figure.value} ${figure.label}`);
      }
    }
    const items = countedItems(sender);
    if (items.length > 0) groups.push({ key: sender.key, title: sender.title, page: sender.page, items });
    if (failingAt(report.needs)) {
      const words = failingWords(report);
      if (words !== "") failing.push({ key: sender.key, words, opens: report.opens && !sender.section, page: sender.page });
    }
    if (report.also !== null) also.push(report.also);
  }
  const needs = groups.reduce((sum, group) => sum + group.items.length, 0);
  return { running, jobs: jobs.join(", "), needs, groups, failing, also, unread };
}

/** The button's words: `1 needs you`, `6 need you`; "" with none, when there is no button. */
export function needsWords(needs: number): string {
  if (needs <= 0) return "";
  return needs === 1 ? "1 needs you" : `${needs} need you`;
}

/** The running words: `12 running`, or `Nothing running`. */
export function runningWords(running: number): string {
  return running > 0 ? `${running} running` : "Nothing running";
}

/** Whether the count line has nothing at all to say but `Nothing running`, so it adds
 * `Nothing needs you`. */
export function nothingAtAll(count: Count): boolean {
  return count.running === 0 && count.needs === 0 && count.jobs === "" && count.failing.length === 0
    && count.unread.length === 0;
}

/** The words that say what could not be read: `couldn't read Comms, Rounds`; "" for none. */
export function unreadWords(unread: readonly string[]): string {
  return unread.length === 0 ? "" : `couldn't read ${unread.join(", ")}`;
}

/** The items of a group in sight: all of them when `more` is set, else the first
 * `GROUP_SHOWN`; with how many are left out. */
export function shownItems(group: CountGroup, more: boolean): { items: RowItem[]; left: number } {
  if (more || group.items.length <= GROUP_SHOWN) return { items: group.items, left: 0 };
  return { items: group.items.slice(0, GROUP_SHOWN), left: group.items.length - GROUP_SHOWN };
}
