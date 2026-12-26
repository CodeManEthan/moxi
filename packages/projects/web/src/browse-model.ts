// The model of Browse in the add form (`add.ts`): `/api/browse`'s answer, parsed, and what
// the panel shows of it. The page server makes every path and joins it with the
// system's own separator, so nothing here splits or joins a path.

/** One folder Browse lists or passes through: its name, and its path as the system writes it. */
export interface Folder {
  name: string;
  path: string;
}

/** A root Browse may list, and how it stands now. */
export interface Root {
  path: string;
  state: "up" | "gone" | "unknown";
}

/** `/api/browse`: the roots, and the folder listed with its folders. */
export interface Browse {
  roots: Root[];
  note: string | null;
  path: string | null;
  root: string | null;
  crumbs: Folder[];
  folders: Folder[];
  more: number;
  problem: string | null;
}

const ROOT_STATES = new Set(["up", "gone", "unknown"]);

const isObj = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);
const isStr = (value: unknown): value is string => typeof value === "string";
const isStrOrNull = (value: unknown): value is string | null => value === null || isStr(value);

function folders(value: unknown): Folder[] | null {
  if (!Array.isArray(value)) return null;
  const out: Folder[] = [];
  for (const one of value) {
    if (!isObj(one) || !isStr(one.name) || !isStr(one.path)) return null;
    out.push({ name: one.name, path: one.path });
  }
  return out;
}

/** `/api/browse`'s value, or null when it isn't one. */
export function parseBrowse(data: unknown): Browse | null {
  if (!isObj(data) || !Array.isArray(data.roots) || !isStrOrNull(data.note) || !isStrOrNull(data.path)
      || !isStrOrNull(data.root) || !isStrOrNull(data.problem) || typeof data.more !== "number") return null;
  const roots: Root[] = [];
  for (const one of data.roots) {
    if (!isObj(one) || !isStr(one.path) || !ROOT_STATES.has(one.state as string)) return null;
    roots.push({ path: one.path, state: one.state as Root["state"] });
  }
  const crumbs = folders(data.crumbs);
  const listed = folders(data.folders);
  if (crumbs === null || listed === null) return null;
  return { roots, note: data.note, path: data.path, root: data.root, crumbs, folders: listed,
           more: data.more, problem: data.problem };
}

/** The route that lists `path`, or Browse's first root when it is null. */
export function browseRoute(path: string | null): string {
  return path === null ? "api/browse" : `api/browse?path=${encodeURIComponent(path)}`;
}

/** What a root that can't be listed says beside its path. */
export const ROOT_WORDS: Record<Root["state"], string> = {
  up: "",
  gone: "isn't there",
  unknown: "can't be read",
};

/** One root as the panel shows it: its path, the words for its state, and whether it is
 * the root of the folder listed. */
export interface RootChoice {
  path: string;
  words: string;
  current: boolean;
}

/** What the panel shows of an answer. */
export interface BrowseView {
  /** The roots, shown only when there is more than one or one can't be listed. */
  roots: RootChoice[];
  crumbs: Folder[];
  folders: Folder[];
  /** The line under the list: none, how many more folders there are, or that there are none. */
  listLine: string;
  problem: string | null;
  note: string | null;
  /** The folder `Use this folder` picks, or null when none is listed. */
  pick: string | null;
}

/** The line under a list of `shown` folders with `more` left out. */
export function listLine(shown: number, more: number): string {
  if (more > 0) return `${more} more ${more === 1 ? "folder isn't" : "folders aren't"} shown. Type the path to reach one.`;
  return shown === 0 ? "No folders here." : "";
}

/** What the panel shows of `browse`. */
export function browseView(browse: Browse): BrowseView {
  const showRoots = browse.roots.length > 1 || browse.roots.some((root) => root.state !== "up");
  return {
    roots: showRoots ? browse.roots.map((root) => ({ path: root.path, words: ROOT_WORDS[root.state],
                                                      current: root.path === browse.root })) : [],
    crumbs: browse.crumbs,
    folders: browse.folders,
    listLine: browse.problem === null && browse.path !== null ? listLine(browse.folders.length, browse.more) : "",
    problem: browse.problem,
    note: browse.note,
    pick: browse.problem === null ? browse.path : null,
  };
}
