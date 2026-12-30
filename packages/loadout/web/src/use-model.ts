// Which of usage's skill loads belong to which skill on the shelf, and the words the page
// says about them: a skill's use line, what the zero covers, and what the count did not
// read. From usage's `/api/skill-loads` beside `/api/view` and `/api/items`. No DOM.
//
// A load joins the skill whose placement the harness loaded, by the folder it loaded from:
// a row's `target`, a stray's `path`, or the folder of a skill Codex brings itself. Where
// the harness's record gave no folder it joins by name, when exactly one skill holds that
// name. Claude Code gives no folder only for a skill with no files, which no placement is,
// so such a load joins nothing.
//
// A count can only miss loads, so a positive count is always drawn, and a skill reads
// unused only when the count read every transcript, nothing it could not tell names the
// skill, loadout knows a folder the skill is placed in, and usage's answer names every harness
// on this machine it stands in among those whose skill loads it counts. A lane in usage's
// `/api/status` doesn't say so: usage reads Pi's requests and none of its skill loads.

import type { ItemsRead, LoadGap, LoadsRead, UsageLane, View } from "./feed.ts";
import { counted, harnessesLine, harnessWord } from "./words.ts";

/** One skill's loads in the window. */
export interface SkillUse {
  /** One count per day, oldest first. */
  counts: number[];
  loads: number;
  /** The distinct main sessions that loaded it. */
  sessions: number;
  /** Epoch seconds of the newest load, null with none. */
  last_at: number | null;
  /** No harness loaded it, and the count can say so. */
  unused: boolean;
}

/** A skill a harness loaded that no row on the shelf holds: a plugin's, a harness's own
 * (Codex's among them) or a project's outside the loadout. */
export interface OutsideUse {
  name: string;
  loads: number;
}

export interface Uses {
  /** By `itemUseKey` or `strayUseKey`. A skill whose use isn't known has no entry. */
  skills: Map<string, SkillUse>;
  /** Most loaded first. */
  outside: OutsideUse[];
  /** The count can say a skill went unused: it read every transcript in the window. */
  complete: boolean;
  /** The harnesses on this machine a skill stands in whose loads usage doesn't count. */
  uncounted: string[];
  /** The same for each skill that stands in one, by the keys of `skills`. */
  uncountedOf: Map<string, string[]>;
  /** The window's days, oldest first. */
  days: string[];
}

export const itemUseKey = (scope: string, kind: string, name: string): string =>
  JSON.stringify([scope, kind, name]);
export const strayUseKey = (harness: string, kind: string, name: string): string =>
  JSON.stringify(["stray", harness, kind, name]);
/** Holds a load of a skill Codex brings itself, which no row on the shelf shows. */
const codexUseKey = (name: string): string => JSON.stringify(["codex-skill", name]);

/** A folder spelled the way usage serves a load's: `\` as `/`, a trailing `/` dropped (not
 * from `/` or `C:/` itself), and all in lower case when it starts with a drive letter. */
export function spellDir(path: string): string {
  let text = path.replaceAll("\\", "/");
  while (text.length > 1 && text.endsWith("/") && !/^[A-Za-z]:\/$/.test(text)) text = text.slice(0, -1);
  return /^[A-Za-z]:(\/|$)/.test(text) ? text.toLowerCase() : text;
}

/** usage has an index the count can be read from. */
export function hasIndex(read: LoadsRead): boolean {
  return !read.missing.some((gap) => gap.code === "index");
}

interface Holder {
  key: string;
  /** loadout knows a folder it is in. */
  placed: boolean;
  /** The harnesses on this machine it stands in. */
  harnesses: string[];
}

interface Holders {
  byDir: Map<string, string>;
  byName: Map<string, string[]>;
  /** The skills with a row on the shelf. */
  all: Holder[];
  /** The keys of Codex's own skills, which have no row. */
  codex: Set<string>;
}

/** Every skill a load can join: the listed ones, the strays and Codex's own. Codex's own
 * take a load so that one with no folder isn't given to a listed skill of the same name. */
function holdersOf(view: View, facts: ItemsRead): Holders {
  const byDir = new Map<string, string>();
  const byName = new Map<string, string[]>();
  const all: Holder[] = [];
  const codex = new Set<string>();
  const hold = (key: string, name: string, dirs: string[]): void => {
    byName.set(name, [...(byName.get(name) ?? []), key]);
    for (const dir of dirs) byDir.set(spellDir(dir), key);
  };
  const add = (key: string, name: string, dirs: string[], harnesses: string[]): void => {
    all.push({ key, placed: dirs.length > 0,
      harnesses: harnesses.filter((harness) => view.present.includes(harness)) });
    hold(key, name, dirs);
  };
  const targets = new Map<string, string[]>();
  const standing = new Map<string, string[]>();
  for (const row of view.rows) {
    if (row.kind !== "skill" || row.target === null || row.scope === null || row.name === null) continue;
    const key = itemUseKey(row.scope, row.kind, row.name);
    targets.set(key, [...(targets.get(key) ?? []), row.target]);
    if (row.harness !== null && row.state !== "off" && row.state !== "missing") {
      standing.set(key, [...(standing.get(key) ?? []), row.harness]);
    }
  }
  for (const skill of view.codex_skills) {
    codex.add(codexUseKey(skill.name));
    hold(codexUseKey(skill.name), skill.name, [skill.path]);
  }
  for (const stray of facts.strays) {
    if (stray.kind !== "skill") continue;
    add(strayUseKey(stray.harness, stray.kind, stray.name), stray.name, [stray.path], [stray.harness]);
  }
  for (const item of view.items) {
    if (item.kind !== "skill") continue;
    const key = itemUseKey(item.scope, item.kind, item.name);
    add(key, item.name, targets.get(key) ?? [], standing.get(key) ?? []);
  }
  return { byDir, byName, all, codex };
}

/** The skills a load or an unsure record names: one, several it can't be told between, or
 * none. */
function joined(record: { harness: string | null; name: string | null; dir: string | null },
                holders: Holders): string[] {
  if (record.dir !== null) {
    const key = holders.byDir.get(spellDir(record.dir));
    return key === undefined ? [] : [key];
  }
  if (record.harness === "claude" || record.name === null) return [];
  return holders.byName.get(record.name) ?? [];
}

/** Each skill's loads, from the whole view and the facts beside it. Null while either can't
 * say which skills there are, and while usage has no index to count from. While usage
 * doesn't say whose loads it counts, no skill reads unused. */
export function usesOf(view: View, facts: ItemsRead | null, read: LoadsRead | null): Uses | null {
  if (read === null || facts === null || facts.problem !== null || view.problem !== null || !hasIndex(read)) {
    return null;
  }
  const holders = holdersOf(view, facts);
  const rows = new Map<string, LoadsRead["rows"]>();
  const outside = new Map<string, number>();
  // Skills whose count can't be told from another's of the same name.
  const mixed = new Set<string>();
  for (const row of read.rows) {
    const keys = joined(row, holders);
    if (keys.length === 1 && !holders.codex.has(keys[0])) rows.set(keys[0], [...(rows.get(keys[0]) ?? []), row]);
    else if (keys.length > 1) for (const key of keys) mixed.add(key);
    else {  // nothing holds it, or Codex brings it itself
      const name = row.name ?? (row.dir === null ? null : spellDir(row.dir).split("/").at(-1) ?? null);
      if (name) outside.set(name, (outside.get(name) ?? 0) + row.loads);
    }
  }
  const unsure = new Set(read.missing.filter((gap) => gap.code === "unsure")
    .flatMap((gap) => joined(gap, holders)));
  const counts = read.harnesses;
  const complete = read.complete && counts !== null;
  const uncountedOf = new Map<string, string[]>();
  for (const { key, harnesses } of holders.all) {
    const not = counts === null ? [] : harnesses.filter((harness) => !counts.includes(harness));
    if (not.length > 0) uncountedOf.set(key, not);
  }
  const skills = new Map<string, SkillUse>();
  for (const { key, placed } of holders.all) {
    if (mixed.has(key)) continue;
    const own = rows.get(key) ?? [];
    const loads = own.reduce((sum, row) => sum + row.loads, 0);
    const unused = loads === 0 && complete && placed && !unsure.has(key) && !uncountedOf.has(key);
    if (loads === 0 && !unused) continue;
    const times = own.map((row) => row.last_at).filter((at): at is number => at !== null);
    skills.set(key, {
      counts: read.days.map((_day, at) => own.reduce((sum, row) => sum + (row.counts[at] ?? 0), 0)),
      loads, sessions: new Set(own.flatMap((row) => row.in)).size,
      last_at: times.length === 0 ? null : Math.max(...times), unused,
    });
  }
  return {
    skills, complete, uncounted: [...new Set([...uncountedOf.values()].flat())], uncountedOf, days: read.days,
    outside: [...outside].map(([name, loads]) => ({ name, loads }))
      .sort((a, b) => b.loads - a.loads || a.name.localeCompare(b.name)),
  };
}

// -- the words ----------------------------------------------------------------------------

export const UNUSED = "unused in 30 days";
export const OUTSIDE_LABEL = "Also loaded in the last 30 days, from outside your loadout";
/** What a count covers, under the tools. */
export const USE_LEGEND = "Counts are how often a harness loaded the skill as a skill in the last 30 days. "
  + "Codex opening a skill it lists counts, even to review it.";
/** What the zero covers, after `USE_LEGEND` while a zero can be drawn. */
export const ZERO_LEGEND = "Unused in 30 days means no harness did. "
  + "A skill only ever opened by its path is drawn unused.";

/** How the page writes a day (`YYYY-MM-DD`) and a moment (epoch seconds). */
export interface UseTimes {
  date(at: string | number): string;
  near(at: number): string;
}

/** The pane's line: `Used 581 times in the last 30 days, in 228 sessions; last Nov 20.` */
export function useLine(use: SkillUse, when: UseTimes): string {
  if (use.loads === 0) return "Not used in the last 30 days.";
  const last = use.last_at === null ? "" : `; last ${when.date(use.last_at)}`;
  return `Used ${counted(use.loads, "time")} in the last 30 days, in ${counted(use.sessions, "session")}${last}.`;
}

/** The line over the unused skills; `chars` is their descriptions' characters, as written. */
export function unusedLine(count: number, chars: string): string {
  return `${counted(count, "skill")} no harness loaded in the last 30 days. A harness lists each skill it gets `
    + `to the model by its description: ${chars} characters together.`;
}

/** `Counted from Claude Code and Codex.`: each harness whose skill loads usage counts
 * (`harnesses`) and whose lane is online, or null when there is none. */
export function countedFrom(harnesses: readonly string[] | null, lanes: readonly UsageLane[]): string | null {
  const online = (harnesses ?? []).filter((harness) =>
    lanes.some((lane) => lane.harness === harness && lane.state === "online"));
  return online.length === 0 ? null : `Counted from ${harnessesLine(online)}.`;
}

/** The pane's line for a skill placed in `harnesses`, whose loads usage doesn't count. */
export function uncountedLine(harnesses: readonly string[]): string {
  return `Loads in ${harnessesLine(harnesses)} are not counted.`;
}

const number = (gap: LoadGap, one: string): string =>
  `${counted(gap.count ?? 0, one)} ${gap.count === 1 ? "is" : "are"}`;

function gapLine(gap: LoadGap, read: LoadsRead, when: UseTimes): string | null {
  const harness = gap.harness === null ? "" : harnessWord(gap.harness);
  switch (gap.code) {
    case "root": return `${harness}'s transcripts could not all be listed.`;
    case "held": return `${number(gap, `${harness} transcript`)} counted as last read: a new read failed.`;
    case "unread":
      if (gap.harness !== null) return `${number(gap, `${harness} transcript`)} not read yet.`;
      return read.last_pass === null ? "No read of the transcripts has finished yet."
        : "The last read of the transcripts did not finish.";
    case "old": return read.last_pass === null ? null : `Last counted ${when.near(read.last_pass)}.`;
    case "compressed": return `${number(gap, `${harness} rollout`)} compressed and not read.`;
    case "archived": return `${number(gap, `archived ${harness} rollout`)} not read.`;
    case "kept":
      return gap.count === null || gap.date === null ? `How long ${harness} keeps transcripts could not be read.`
        : `${harness} keeps ${counted(gap.count, "day")} of transcripts: counted since ${when.date(gap.date)}.`;
    default: return null;
  }
}

/** What the count did not read, in one line; null when it read everything and could tell
 * every load. `uncounted` are the harnesses a skill stands in that usage doesn't count. */
export function gapsLine(read: LoadsRead, when: UseTimes, uncounted: readonly string[] = []): string | null {
  const index = read.missing.find((gap) => gap.code === "index");
  if (index !== undefined) return `Skill use is not counted: ${index.note ?? "usage has no index yet"}.`;
  const lines: string[] = [];
  const reading = read.running && !read.complete;
  if (reading) lines.push("Still reading transcripts.");
  const unsure = new Map<string, number>();
  for (const gap of read.missing) {
    if (gap.code === "unsure") {
      if (gap.harness !== null) unsure.set(gap.harness, (unsure.get(gap.harness) ?? 0) + (gap.count ?? 0));
    } else if (!(reading && (gap.code === "unread" || gap.code === "old"))) {
      const line = gapLine(gap, read, when);
      if (line !== null) lines.push(line);
    }
  }
  for (const [harness, count] of unsure) {
    lines.push(`${counted(count, `${harnessWord(harness)} skill read`)} could not be told apart: `
      + `${count === 1 ? "that skill shows" : "those skills show"} no zero.`);
  }
  if (uncounted.length > 0) {
    lines.push(`Loads in ${harnessesLine(uncounted)} are not counted: skills placed there show no zero.`);
  }
  return lines.length === 0 ? null : lines.join(" ");
}

/** Asks usage for a pass when the count is old and none runs: once for each count, so a
 * pass that never ends is not asked for again and again. */
export class PassAsk {
  #asked: number | null | undefined = undefined;

  /** Whether to ask now, for the count `read`; asking is then done for it. */
  due(read: LoadsRead): boolean {
    if (read.running || !hasIndex(read) || !read.missing.some((gap) => gap.code === "old")) return false;
    if (this.#asked !== undefined && this.#asked === read.last_pass) return false;
    this.#asked = read.last_pass;
    return true;
  }
}
