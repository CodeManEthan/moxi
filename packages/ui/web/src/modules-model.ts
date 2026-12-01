// The Modules page's words, worked out with no DOM so the tests can read them: Health from
// the kept doctor run. Every line here is put into the page as text, never as HTML.
//
// The rule for a row about a part that is not installed: a kept row that carries the
// `needs` mark is left out of every line, count and list here. Nothing else about a row
// decides it, and nothing here names a row or a module to hide.

import type { Times } from "./client.ts";
import { healthEntries, healthRest, healthWords } from "./health-model.ts";
import type { Checks, HealthEntry } from "./health-model.ts";

/** The core's name in the listing and the kept run. */
export const CORE = "moxi";
/** Past this many failing and warning checks together, the warnings fold into one line. */
export const PAST = 5;

/** A module's name as the page writes it: `the core` for the core. */
export function moduleWords(name: string): string {
  return name === CORE ? "the core" : name;
}

/** `a`, `a and b`, `a, b and c`. */
export function joinAnd(items: readonly string[]): string {
  if (items.length <= 1) return items.join("");
  return `${items.slice(0, -1).join(", ")} and ${items[items.length - 1]}`;
}

export function count(n: number, one: string, many: string): string {
  return `${n} ${n === 1 ? one : many}`;
}

/** The address of a module's opened row. */
export function moduleRoute(name: string): string {
  return `modules/${name}`;
}

/** One failing or warning check as Health lists it. */
export interface Problem extends HealthEntry {
  /** The module as the page writes it. */
  who: string;
  /** The route its module's name links to, or null when it is plain. */
  link: string | null;
}

/** What the Health group draws. */
export interface HealthView {
  /** The line's words. */
  parts: Array<{ text: string; heavy?: boolean }>;
  /** At the line's right: `checked <time>`, `Checking again…` while a run goes after a kept
   * one, or "". */
  right: string;
  /** Whether `Check again` is offered: not while a run goes. */
  checkAgain: boolean;
  /** The problems drawn in full. */
  problems: Problem[];
  /** Past five, the warnings folded into one line, with the problems it holds. */
  folded: { text: string; problems: Problem[] } | null;
  /** The line under the problems, or "". */
  foot: string;
}

/**
 * The Health group for the kept run. `listed` is the modules the current `ui.modules`
 * lists, or null before the first value, when no module's name links; the core's links
 * once there is a value.
 */
export function healthView(value: Checks | null, listed: ReadonlySet<string> | null, times: Times): HealthView {
  const kept = value !== null && value.at !== null;
  const running = value?.running === true;
  const right = !kept ? "" : running ? "Checking again…" : `checked ${times.near(value.at as string)}`;
  const entries = healthEntries(value);
  const problems = entries.map((entry): Problem => ({
    ...entry,
    who: moduleWords(entry.module),
    link: listed !== null && (entry.module === CORE || listed.has(entry.module)) ? moduleRoute(entry.module) : null,
  }));
  let folded: HealthView["folded"] = null;
  let full = problems;
  if (problems.length > PAST) {
    const warns = problems.filter((problem) => !problem.failing);
    if (warns.length > 0) {
      full = problems.filter((problem) => problem.failing);
      const names = [...new Set(warns.map((problem) => problem.module))].sort().map(moduleWords);
      folded = { text: `${count(warns.length, "warning", "warnings")}, in ${joinAnd(names)}`, problems: warns };
    }
  }
  let foot = "";
  if (problems.length > 0 && healthRest(value, { leaveOutMarked: true }) !== "") {
    foot = running ? `Every other check passed at ${times.near(value?.at as string)}` : "Every other check passes";
  }
  return { parts: healthWords(value), right, checkAgain: !running, problems: full, folded, foot };
}

/** What the page says, dim beside the press, when a press got no 200: `status` 0 is no
 * answer at all. */
export function pressFailure(status: number): string {
  if (status === 0) return "No answer from the shell.";
  if (status === 403) return "This browser is signed out.";
  return `The shell answered ${status}.`;
}
