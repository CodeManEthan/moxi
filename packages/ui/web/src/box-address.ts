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

function encodeSegment(value: string): string {
  // The browser treats whole dot segments as relative navigation.
  if (value === "." || value === "..") return "~2E".repeat(value.length);
  return encodeURIComponent(value)
    .replace(/[!'()*~]/g, (character) => `~${character.charCodeAt(0).toString(16).toUpperCase()}`) // noqa: MX7 -- hex byte in a box address
    .replace(/%/g, "~");
}

function decodeSegment(value: string): string {
  // Older links can still use percent escapes when followed within the page.
  return decodeURIComponent(value.replace(/~([0-9a-f]{2})/gi, "%$1"));
}

/** Reads the route under Home. One trailing slash is allowed. */
export function readBoxRoute(route: string): BoxAddress | null {
  const match = /^box\/([^/]+)\/([^/?#]+)(?:\/([^/?#]+))?\/?$/.exec(route);
  if (match === null || !STATES.some((state) => state === match[1])) return null;
  const [, word, rawId, rawExtra] = match;
  const state = word as BoxState;
  try {
    if (state === "new") {
      const id = decodeSegment(rawId);
      if (id === "helper" && rawExtra !== undefined) return { state, id, from: decodeSegment(rawExtra) };
      return rawExtra === undefined && (id === "helper" || id === "project-preset") ? { state, id } : null;
    }
    if (rawExtra !== undefined) return null;
    const separator = state === "preset" ? rawId.indexOf(":") : -1;
    if (separator === -1) return { state, id: decodeSegment(rawId) };
    if (separator === 0 || separator === rawId.length - 1) return null;
    return { state, id: decodeSegment(rawId.slice(0, separator)), name: decodeSegment(rawId.slice(separator + 1)) };
  } catch {
    return null;
  }
}

/** Builds the route under Home. Each escaped byte is written as a tilde and two hex digits. */
export function boxRoute(state: BoxState, id: string, more: string | null = null): string {
  const head = `box/${state}/${encodeSegment(id)}`;
  if (!more) return head;
  if (state === "preset") return `${head}:${encodeSegment(more)}`;
  if (state === "new" && id === "helper") return `${head}/${encodeSegment(more)}`;
  return head;
}
