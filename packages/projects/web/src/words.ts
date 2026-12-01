// The page's words for a time, a root and a kind, with no DOM so the Node tests read them.
// A time is worded by ui's shared formatter, in the shown zone and clock, against `now`:
// the time alone on today's date, `yesterday` or `tomorrow`, a weekday within six days
// either side, else its date. The formatter is passed in, so the tests read the same words
// in any zone and locale.

import type { Times } from "/m/ui/client.js";

/** Line one's fact for the newest activity: `last active 19:09`, `last active Fri 22:10`. */
export function lastActive(at: number, now: number, clock: Times): string {
  return `last active ${clock.near(at, { now, words: true })}`;
}

/** The day of `at` against `now`: `today`, `yesterday`, `tomorrow`, a weekday within six
 * days either side (`Fri`), else its date (`Oct 10`). */
export function dayWord(at: number, now: number, clock: Times): string {
  return clock.date(at, { now, words: true });
}

/** Whether `home` is a Windows path: a drive letter, or a `\\` start. */
function isWindowsHome(home: string): boolean {
  return /^[A-Za-z]:/.test(home) || home.startsWith("\\\\");
}

/**
 * A path as the page writes it: `~` when it is `home`, `~/rest` (`~\rest`) when it
 * continues `home` after a separator, else in full; in full too with no `home`. A Windows
 * home is compared without case, and takes either separator; any other takes `/` and is
 * compared as it is. `/home/you2` is not under `/home/you`.
 */
export function homeForm(path: string, home: string | null): string {
  if (home === null || home === "") return path;
  const windows = isWindowsHome(home);
  const seps = windows ? /[\\/]+$/ : /\/+$/;
  const base = home.replace(seps, "");
  if (base === "") return path;
  const same = (a: string, b: string): boolean => (windows ? a.toLowerCase() === b.toLowerCase() : a === b);
  if (path.length < base.length || !same(path.slice(0, base.length), base)) return path;
  const rest = path.slice(base.length);
  if (rest === "" || (windows ? /^[\\/]+$/ : /^\/+$/).test(rest)) return "~";
  const sep = rest[0];
  if (sep !== "/" && !(windows && sep === "\\")) return path;
  return `~${rest}`;
}

/** The kind as line one names it after the root, or null for a code project. */
export function kindWord(kind: string): string | null {
  if (kind === "project") return null;
  if (kind === "agent") return "agent's home";
  return kind;
}

/** The kind as a kind menu names it: `code project`, `agent's home`, else its name. */
export function kindName(kind: string): string {
  if (kind === "project") return "code project";
  return kindWord(kind) as string;
}

/** The kind as the opened project's `Folder` row names it. */
export function kindPhrase(kind: string): string {
  if (kind === "project") return "a code project";
  if (kind === "agent") return "an agent's home";
  return kind;
}
