// The page's addresses: what follows `/m/usage/` names the tab that is open and, inside it,
// the one piece that is open: a plan window's working on Overview, one session (and one of
// its subagents) in its own tab, two sessions side by side. `parseAddress` reads a route
// into that and `addressRoute` writes it back, so that every address the page writes is
// read back as what it was written for. The range, the filters, the measure, the open
// session tabs and each tab's own state are not in the address: they are held for the
// document's life. One address sets a filter as it opens Sessions: `project/<key>`, which
// other pages link to. Main's older addresses still open what they named: `models` opens
// Prices with its Models table in view, and `kinds` opens Overview with its Token kinds
// line open. No DOM here.

/** The sections that open under the filter line and take nothing after their name. */
export type SectionName = "windows" | "projects" | "folders" | "models" | "kinds" | "prices";

/** One session by its harness and id. */
export interface SessionKey {
  harness: string;
  session: string;
}

/** What is open. */
export type Address =
  /** The page with nothing opened. */
  | { piece: "none" }
  /** A route that names nothing the page has: the page with nothing opened, and a line
   * at its foot. */
  | { piece: "unknown" }
  /** One plan window's row. */
  | { piece: "limit"; harness: string; limit: string; minutes: number }
  /** The Sessions section; with `session`, that session of `harness` opened in it; with
   * `agent`, that subagent's requests opened in the session. `agent` is null without a
   * session, and `harness` and `session` are null together. */
  | { piece: "sessions"; harness: string | null; session: string | null; agent: string | null }
  /** The page with the Project filter set to `key`, the range as it stands, nothing
   * opened. */
  | { piece: "project"; key: string }
  /** Two sessions side by side. */
  | { piece: "compare"; a: SessionKey; b: SessionKey }
  | { piece: SectionName };

export const NOTHING_OPEN: Address = { piece: "none" };
export const SESSIONS: Address = { piece: "sessions", harness: null, session: null, agent: null };

const SECTIONS: readonly SectionName[] = ["windows", "projects", "folders", "models", "kinds", "prices"];
const UNKNOWN: Address = { piece: "unknown" };
/** A route that names nothing the page has. */
export const UNKNOWN_ADDRESS: Address = UNKNOWN;

/** A route's segments decoded; null when one is empty or is not a percent-encoding. */
function segments(path: string): string[] | null {
  const out: string[] = [];
  for (const part of path.split("/")) {
    if (part === "") return null;
    try {
      out.push(decodeURIComponent(part));
    } catch {
      return null;
    }
  }
  return out;
}

/**
 * What a route opens. Slashes around it, a query and a fragment are not part of it.
 *
 * - `""`: nothing.
 * - `limit/<harness>/<limit_id>/<minutes>`: that window's row; the minutes are a whole
 *   number of one or more, written without a leading zero.
 * - `sessions`, `sessions/<harness>/<id>`, `sessions/<harness>/<id>/<agent>`.
 * - `windows`, `projects`, `folders`, `models`, `kinds`, `prices`.
 * - `project/<key>`: Sessions with the Project filter set to that key.
 * - `compare/<harness>/<id>/<harness>/<id>`: two sessions side by side.
 *
 * Every other route is unknown, among them the views the page had before its sections:
 * `daily`, `terms` and `session/<id>`.
 */
export function parseAddress(route: string): Address {
  const path = route.split(/[?#]/)[0].replace(/^\/+|\/+$/g, "");
  if (path === "") return NOTHING_OPEN;
  const parts = segments(path);
  if (parts === null) return UNKNOWN;
  const [head, ...rest] = parts;
  if (head === "limit") {
    if (rest.length !== 3 || !/^[1-9]\d*$/.test(rest[2])) return UNKNOWN;
    const minutes = Number(rest[2]);
    if (!Number.isSafeInteger(minutes)) return UNKNOWN;
    return { piece: "limit", harness: rest[0], limit: rest[1], minutes };
  }
  if (head === "sessions") {
    if (rest.length === 0) return SESSIONS;
    if (rest.length < 2 || rest.length > 3) return UNKNOWN;
    return { piece: "sessions", harness: rest[0], session: rest[1], agent: rest[2] ?? null };
  }
  if (head === "project") return rest.length === 1 ? { piece: "project", key: rest[0] } : UNKNOWN;
  if (head === "compare") {
    if (rest.length !== 4) return UNKNOWN;
    return { piece: "compare", a: { harness: rest[0], session: rest[1] }, b: { harness: rest[2], session: rest[3] } };
  }
  if (rest.length === 0 && (SECTIONS as readonly string[]).includes(head)) return { piece: head as SectionName };
  return UNKNOWN;
}

/** The route that opens `address`: what the page writes after `/m/usage/`. Nothing
 * opened, and an address the page does not know, are the page's own route, `""`. */
export function addressRoute(address: Address): string {
  switch (address.piece) {
    case "none":
    case "unknown":
      return "";
    case "limit":
      return ["limit", address.harness, address.limit, String(address.minutes)].map(encodeURIComponent).join("/");
    case "sessions": {
      if (address.harness === null || address.session === null) return "sessions";
      const parts = ["sessions", address.harness, address.session];
      if (address.agent !== null) parts.push(address.agent);
      return parts.map(encodeURIComponent).join("/");
    }
    case "project":
      return `project/${encodeURIComponent(address.key)}`;
    case "compare":
      return ["compare", address.a.harness, address.a.session, address.b.harness, address.b.session]
        .map(encodeURIComponent).join("/");
    default:
      return address.piece;
  }
}

/** The path of the page at `address`. */
export function addressPath(address: Address): string {
  return `/m/usage/${addressRoute(address)}`;
}

/** Whether two addresses open the same piece. */
export function sameAddress(a: Address, b: Address): boolean {
  return a.piece === b.piece && addressRoute(a) === addressRoute(b);
}

/** `projects` and `folders` are two names of one section: the address as the install
 * has it, Folders where projects is not installed and Projects where it is. */
export function settled(address: Address, folders: boolean): Address {
  if (address.piece !== "projects" && address.piece !== "folders") return address;
  return { piece: folders ? "folders" : "projects" };
}

/** One session of the Sessions section, or one of its subagents. */
export function sessionAddress(harness: string, session: string, agent: string | null = null): Address {
  return { piece: "sessions", harness, session, agent };
}

/** The page filtered to project `key`, which the Projects page links to. */
export function projectAddress(key: string): Address {
  return { piece: "project", key };
}

/** One plan window's row. */
export function limitAddress(harness: string, limit: string, minutes: number): Address {
  return { piece: "limit", harness, limit, minutes };
}

/** The page's five fixed tabs, in their order. */
export const FIXED_TABS = ["overview", "windows", "sessions", "projects", "prices"] as const;
export type FixedTab = typeof FIXED_TABS[number];

/** The tab an address shows: one of the five fixed tabs (Projects stands for Folders
 * too), `session:<harness>/<id>` for one session's own tab, or `compare` for two side by
 * side. Overview shows the page itself, a plan window's working, main's `kinds` and an
 * address the page does not have; Prices shows main's `models`; Sessions shows a
 * project's address. */
export function tabOf(address: Address): string {
  switch (address.piece) {
    case "none":
    case "unknown":
    case "limit":
    case "kinds":
      return "overview";
    case "windows":
      return "windows";
    case "project":
      return "sessions";
    case "sessions":
      return address.harness === null || address.session === null ? "sessions"
        : sessionTabKey({ harness: address.harness, session: address.session });
    case "projects":
    case "folders":
      return "projects";
    case "models":
    case "prices":
      return "prices";
    case "compare":
      return "compare";
  }
}

/** A session tab's key, as the tab strip and `tabOf` name it. */
export function sessionTabKey(key: SessionKey): string {
  return `session:${key.harness}/${key.session}`;
}

/** The address a fixed tab opens. */
export function tabAddress(tab: FixedTab, folders: boolean): Address {
  switch (tab) {
    case "overview":
      return NOTHING_OPEN;
    case "sessions":
      return SESSIONS;
    case "projects":
      return { piece: folders ? "folders" : "projects" };
    default:
      return { piece: tab };
  }
}

/** The view of the page an address stands in, as far as history goes: its tab, and in a
 * session's tab whether a subagent is open. Opening a plan window's working, the Token
 * kinds line or the Models table moves to no other view, nor does opening a subagent of
 * the one open. */
export function historyView(address: Address): string {
  const tab = tabOf(address);
  return address.piece === "sessions" && address.agent !== null ? `${tab}/agents` : tab;
}

/** Whether moving from one address to another adds a history entry: only when it moves
 * to another view (`historyView`). Within a view the page rewrites the entry it is on. */
export function addsHistoryEntry(from: Address, to: Address): boolean {
  return historyView(from) !== historyView(to);
}

/** The browser address the page writes when the piece that is open changes. Null when
 * the address already says it, or when the document is not at the page. */
export function addressWrite(address: Address, pathname: string): string | null {
  if (!/^\/m\/usage(\/|$)/.test(pathname)) return null;
  const path = addressPath(address);
  return path === pathname ? null : path;
}

// --- the open session tabs ---------------------------------------------------------------

const same = (a: SessionKey, b: SessionKey): boolean => a.harness === b.harness && a.session === b.session;

/** The open session tabs with `key` among them: added at the end when it is not open. */
export function withTab(tabs: readonly SessionKey[], key: SessionKey): SessionKey[] {
  return tabs.some((tab) => same(tab, key)) ? [...tabs] : [...tabs, { harness: key.harness, session: key.session }];
}

/** The open session tabs without `key`, and the tab that takes its place: the one after
 * it, else the new last one, else none. */
export function withoutTab(tabs: readonly SessionKey[], key: SessionKey): { tabs: SessionKey[]; next: SessionKey | null } {
  const at = tabs.findIndex((tab) => same(tab, key));
  if (at < 0) return { tabs: [...tabs], next: null };
  const rest = tabs.filter((_, i) => i !== at);
  return { tabs: rest, next: rest[Math.min(at, rest.length - 1)] ?? null };
}

/** A session tab's key read back into its session; null for any other key. */
export function sessionOfTab(key: string): SessionKey | null {
  const found = /^session:([^/]+)\/(.+)$/.exec(key);
  return found === null ? null : { harness: found[1], session: found[2] };
}
