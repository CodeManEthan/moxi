// Home's box address grammar, shared by the shell and the launcher.

const STATES = [
  "again",
  "edit-helper",
  "edit-preset",
  "edit-seat",
  "name",
  "new",
  "preset",
  "project",
  "resume",
  "seat",
] as const;

export type BoxState = typeof STATES[number];

export interface BoxAddress {
  state: BoxState;
  id: string;
  name?: string;
  from?: string;
}

// These characters survive URL parsing and the shell's raw-path check as written.
const NEEDS_ESCAPE = /[^a-zA-Z0-9_.:~-]/;

function fitsPath(value: string): boolean {
  return value !== "" && value !== "." && value !== ".." && !NEEDS_ESCAPE.test(value);
}

function queryFields(search: string): Map<string, string> | null {
  const fields = new Map<string, string>();
  if (search === "") return fields;
  try {
    for (const pair of search.split("&")) {
      const [key, value] = pair.split("=", 2);
      if (value === undefined || value === "" || fields.has(key) || pair.indexOf("=") !== pair.lastIndexOf("=")) return null;
      fields.set(key, decodeURIComponent(value.replace(/\+/g, " ")));
    }
  } catch {
    return null;
  }
  return fields;
}

/** Reads the route under Home. One trailing slash is allowed before the query. */
export function readBoxRoute(route: string): BoxAddress | null {
  const cut = route.indexOf("?");
  const path = cut === -1 ? route : route.slice(0, cut);
  const match = /^box\/([^/]+)(?:\/([^/]+)(?:\/([^/]+))?)?\/?$/.exec(path);
  if (match === null || !STATES.some((state) => state === match[1])) return null;
  const [, word, rawId, rawExtra] = match;
  let segment: string | undefined;
  let extra: string | undefined;
  try {
    // In-document links can still use the older percent-encoded path segments.
    segment = rawId === undefined ? undefined : decodeURIComponent(rawId);
    extra = rawExtra === undefined ? undefined : decodeURIComponent(rawExtra);
  } catch {
    return null;
  }
  const state = word as BoxState;
  const fields = queryFields(cut === -1 ? "" : route.slice(cut + 1));
  if (fields === null) return null;
  if (state === "new") {
    if (segment === "project-preset" && extra === undefined && fields.size === 0) return { state, id: segment };
    if (segment !== "helper") return null;
    const from = fields.get("from");
    if (fields.size === 0) return extra === undefined ? { state, id: segment } : { state, id: segment, from: extra };
    return fields.size === 1 && from !== undefined && extra === undefined ? { state, id: segment, from } : null;
  }
  if (extra !== undefined) return null;
  if (segment === undefined) {
    const id = fields.get("id");
    const name = fields.get("name");
    if (id === undefined || (state === "preset" && id.includes(":"))) return null;
    if (fields.size === 1) return { state, id };
    return state === "preset" && fields.size === 2 && name !== undefined ? { state, id, name } : null;
  }
  if (fields.size !== 0) return null;
  const separator = state === "preset" ? segment.indexOf(":") : -1;
  if (separator === -1) return { state, id: segment };
  const id = segment.slice(0, separator);
  const name = segment.slice(separator + 1);
  return id !== "" && name !== "" ? { state, id, name } : null;
}

/** Builds the route under Home. Values that need escaping go in the query string. */
export function boxRoute(state: BoxState, id: string, more: string | null = null): string {
  const head = `box/${state}`;
  if (state === "new") {
    if (id !== "helper" || !more) return `${head}/${id}`;
    return fitsPath(more) ? `${head}/helper/${more}` : `${head}/helper?${new URLSearchParams({ from: more })}`;
  }
  const name = state === "preset" && more ? more : null;
  const segment = name === null ? id : `${id}:${name}`;
  if (fitsPath(segment)) return `${head}/${segment}`;
  const fields = new URLSearchParams({ id });
  if (name !== null) fields.set("name", name);
  return `${head}?${fields}`;
}
