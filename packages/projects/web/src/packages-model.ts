// The packages list's model: which Moxi packages a project's agents are told about at a
// start, as `/api/packages` gives them, and the list each form writes with
// `/api/packages-set`. The project keeps the names that are off, so a package installed
// later is ticked everywhere by itself.
//
// A row's words are the ones ui's own page shows for the package: its short summary where
// it sets one, else its summary. The add form leaves out of its list each package that
// puts a question of its own on the form, and writes `rounds` into the list when rounds'
// question is answered no. Edit shows every package; at Save it reads the list again and
// changes in it only the ticks changed on its page, so the names the page doesn't show,
// and a name another page changed meanwhile, stay as they are: nothing left out comes
// back by itself.

/** One package that has a text at an agent's start. */
export interface PackageRow {
  name: string;
  short_summary: string;
  summary: string;
  ticked: boolean;
}

/** `/api/packages`: the packages, whether this page may change the list, the note that
 * says why not, and every name the project's list holds, shown or not. */
export interface Packages {
  packages: PackageRow[];
  changeable: boolean;
  note: string | null;
  left_out: string[];
}

/** The list's heading and the line under it. */
export const TOLD_ABOUT = "What its agents are told about";
export const TOLD_SAYS = "Each of these adds a few lines when an agent starts here.";
/** Edit's two lines below the list. */
export const NEXT_START = "It counts from an agent's next start.";
export const NOT_LAUNCHED = "An agent you start without Moxi's launcher is still told about all of them.";
/** The line for a list that couldn't be read. */
export const NOT_READ = "Which packages its agents are told about couldn't be read right now.";
/** What Edit's Save says when the list couldn't be read again before its write. */
export const NOT_READ_AGAIN = "the list of what its agents are told about couldn't be read again, so it wasn't " +
  "written; try Save again";
/** More settings' line names the list with these words. */
export const MORE_PART = "what its agents are told about";
/** The package whose own question, answered no, also leaves it out of the list. */
export const ROUNDS = "rounds";

const isText = (value: unknown): value is string => typeof value === "string";

/** `/api/packages`'s value, or null when it isn't one. `left_out` is empty where the
 * answer has none. */
export function parsePackages(data: unknown): Packages | null {
  if (typeof data !== "object" || data === null) return null;
  const { packages, changeable, note, left_out: leftOut } = data as Record<string, unknown>;
  if (!Array.isArray(packages) || typeof changeable !== "boolean" || !(note === null || isText(note))) return null;
  if (leftOut !== undefined && !(Array.isArray(leftOut) && leftOut.every(isText))) return null;
  const rows: PackageRow[] = [];
  for (const item of packages) {
    if (typeof item !== "object" || item === null) return null;
    const { name, short_summary: short, summary, ticked } = item as Record<string, unknown>;
    if (!isText(name) || !isText(short) || !isText(summary) || typeof ticked !== "boolean") return null;
    rows.push({ name, short_summary: short, summary, ticked });
  }
  return { packages: rows, changeable, note, left_out: [...(leftOut ?? [])] };
}

/** `/api/packages-set`'s value, the list as kept now, or null when it isn't one. */
export function parseLeftOut(data: unknown): { key: string; left_out: string[] } | null {
  if (typeof data !== "object" || data === null) return null;
  const { key, left_out: leftOut } = data as Record<string, unknown>;
  if (!isText(key) || !Array.isArray(leftOut) || !leftOut.every(isText)) return null;
  return { key, left_out: [...leftOut] };
}

/** The words a row shows, by ui's rule: the short summary where the package sets one. */
export function packageWords(row: PackageRow): string {
  return row.short_summary || row.summary;
}

/** The modules that put a question of their own on the form. */
export function ownQuestions(questions: readonly { module: string }[]): Set<string> {
  return new Set(questions.map((question) => question.module));
}

/** The rows a form draws: every package but those in `own`. */
export function shownRows(value: Packages | null, own: ReadonlySet<string> = new Set()): PackageRow[] {
  return (value?.packages ?? []).filter((row) => !own.has(row.name));
}

/** Each row's tick as the read gave it. */
export function ticksOf(value: Packages | null): Map<string, boolean> {
  return new Map((value?.packages ?? []).map((row) => [row.name, row.ticked]));
}

/** Whether an add's answers (`module.key=value` each) hold a question of `module`
 * answered no. */
export function answeredNo(answers: readonly string[], module: string): boolean {
  return answers.some((entry) => {
    const at = entry.indexOf("=");
    return at > 0 && entry.slice(0, at).startsWith(`${module}.`) && entry.slice(at + 1) === "no";
  });
}

/** The list an add writes for the new project, or null when it writes none: none
 * without a read, on a page that may not change it, or with no package to list. It
 * holds each shown row that is unticked, and `rounds` when the answers hold rounds'
 * question answered no. Empty when all are ticked, so the add then writes nothing. */
export function addList(value: Packages | null, ticks: ReadonlyMap<string, boolean>,
    { own, answers }: { own: ReadonlySet<string>; answers: readonly string[] }): string[] | null {
  if (value === null || !value.changeable || value.packages.length === 0) return null;
  const names = shownRows(value, own).filter((row) => ticks.get(row.name) === false).map((row) => row.name);
  if (answeredNo(answers, ROUNDS) && !names.includes(ROUNDS)) names.push(ROUNDS);
  return names;
}

/** The list Edit writes, or null without both reads: `fresh`, the project's list read
 * again at Save, with each tick changed on this page since `read`, the one the page drew,
 * applied to it. A name the page didn't change stays as `fresh` holds it, so a name
 * another page left out in the meantime stays out. */
export function editList(fresh: Packages | null, read: Packages | null,
    ticks: ReadonlyMap<string, boolean>): string[] | null {
  if (fresh === null || read === null) return null;
  const changed = new Map(read.packages.filter((row) => ticks.has(row.name) && ticks.get(row.name) !== row.ticked)
    .map((row) => [row.name, ticks.get(row.name) === false]));
  const names = new Set([...fresh.packages.map((row) => row.name), ...fresh.left_out, ...changed.keys()]);
  return [...names].filter((name) => changed.get(name) ?? fresh.left_out.includes(name));
}

/** Whether a tick differs from the read. */
export function ticksChanged(value: Packages | null, ticks: ReadonlyMap<string, boolean>): boolean {
  return (value?.packages ?? []).some((row) => ticks.get(row.name) !== row.ticked);
}

/** More settings' line: what the fold holds, the list among it while there is one. */
export function moreSettingsLine({ notes, list }: { notes: boolean; list: boolean }): string {
  return ["Kind", "a different name", ...(notes ? ["notes folder"] : []), ...(list ? [MORE_PART] : [])].join(", ");
}

/** The lines an add says when the project was made but its list wasn't written, with
 * `text`, the reason. */
export function listNotWritten(text: string, key: string): string[] {
  return [`${key} was added, but which packages its agents are told about wasn't saved.`, text,
          "Change it in Edit on the Projects page."];
}
