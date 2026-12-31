// The Connector page's frame, with no DOM so the Node tests can drive it: its groups in
// their order, the one thing open and its address, and how each of its reads stands.
//
// The address is the route after `/m/connector/`: `""` the page with nothing open, or one
// of `door`, `shut`, `today`, `today/<day>`, `signed-in`, `signed-in/<id>` (Revoke's
// confirm of the sign-in `id`), `add`, `refused`, `refused/<day>` and `offers`. One thing is open at a time. An address the page can't
// read, or one naming a thing the page doesn't draw now, opens the page as it is.

import type { ApiResult } from "/m/ui/client.js";

/** The page's module, whose page the address belongs to. */
export const MODULE = "connector";

/** The page's groups, in their order. */
export const GROUPS = Object.freeze([
  { key: "door", title: "Door" },
  { key: "today", title: "Today" },
  { key: "signed-in", title: "Signed in" },
  { key: "refused", title: "Refused" },
  { key: "offers", title: "Offers" },
] as const);
export type GroupKey = (typeof GROUPS)[number]["key"];

/** What an address opens. */
export type OpenKind = "door" | "shut" | "today" | "signed-in" | "revoke" | "add" | "refused" | "offers";

/** One thing open, with its day for `today` and `refused`, and for `revoke` the sign-in's
 * id; null is nothing open. */
export interface Open {
  kind: OpenKind;
  day: string | null;
  grant?: string;
}

const PLAIN = new Set<OpenKind>(["door", "shut", "today", "signed-in", "add", "refused", "offers"]);
const DAYS = new Set<OpenKind>(["today", "refused"]);

function isDay(text: string): boolean {
  return /^\d{4}-\d{2}-\d{2}$/.test(text) && !Number.isNaN(Date.parse(`${text}T00:00:00Z`));
}

/** The thing a route opens: null for the page with nothing open, and for a route the page
 * can't read. */
export function parseRoute(route: string): Open | null {
  const parts = route.replace(/^\/+|\/+$/g, "").split("/");
  const kind = parts[0] as OpenKind;
  if (!PLAIN.has(kind)) return null;
  if (parts.length === 1) return { kind, day: null };
  if (parts.length === 2 && kind === "signed-in" && parts[1] !== "") {
    return { kind: "revoke", day: null, grant: parts[1] };
  }
  if (parts.length === 2 && DAYS.has(kind) && isDay(parts[1])) return { kind, day: parts[1] };
  return null;
}

/** The route of what is open. */
export function routeOf(open: Open | null): string {
  if (open === null) return "";
  if (open.kind === "revoke") return `signed-in/${open.grant ?? ""}`;
  return open.day === null ? open.kind : `${open.kind}/${open.day}`;
}

/** The group a thing open stands in. */
export function groupOf(kind: OpenKind): GroupKey {
  if (kind === "shut") return "door";
  if (kind === "add" || kind === "revoke") return "signed-in";
  return kind;
}

/** What the page can open now: the kinds it draws, the days it keeps for `today` and
 * `refused`, the live sign-ins Revoke can name. A thing not drawn, a day not kept or an id
 * that isn't a live one opens nothing. */
export interface Openable {
  kinds: ReadonlySet<OpenKind>;
  days?: readonly string[];
  grants?: readonly string[];
}

export function resolve(open: Open | null, can: Openable): Open | null {
  if (open === null || !can.kinds.has(open.kind)) return null;
  if (open.kind === "revoke" && !(can.grants ?? []).includes(open.grant ?? "")) return null;
  if (open.day !== null && !(can.days ?? []).includes(open.day)) return null;
  return open;
}

/** A press on what opens `kind`: it opens, closing whatever else was open, or closes when
 * it was the thing open. */
export function toggled(open: Open | null, kind: OpenKind, day: string | null = null,
                        grant: string | null = null): Open | null {
  if (open !== null && open.kind === kind && open.day === day && (open.grant ?? null) === grant) return null;
  return grant === null ? { kind, day } : { kind, day, grant };
}

// -- the reads ----------------------------------------------------------------------------

/** How long a first read shows nothing, before `Reading…`. */
export const READING_AFTER_MS = 400;
export const READING = "Reading…";
/** How often Door and Signed in are read while the page is shown. */
export const REFRESH_MS = 30_000;

export const NOT_ANSWERING = "The connector's page server isn't answering.";
export const UNREADABLE_ANSWER = "The connector's page server gave an answer this page can't read.";

export function statusWords(status: number): string {
  return `The connector's page server answered with status ${status}.`;
}

/** What a read answered: its value when it is one the page can draw, else why not. An
 * answer whose `state` is `error` is drawn as its `detail`. */
export type Read<T> = { ok: true; value: T } | { ok: false; error: string };

export function readOf<T extends { state: string; detail: string | null }>(
  result: ApiResult, parse: (data: unknown) => T | null,
): Read<T> {
  if (result.status === 0 || result.status === 502 || result.status === 504) {
    return { ok: false, error: NOT_ANSWERING };
  }
  if (result.status !== 200) return { ok: false, error: statusWords(result.status) };
  const value = parse(result.data);
  if (value === null) return { ok: false, error: UNREADABLE_ANSWER };
  if (value.state === "error") return { ok: false, error: value.detail ?? UNREADABLE_ANSWER };
  return { ok: true, value };
}

/** One read the page keeps: the last answer that could be drawn, and the error of the
 * last read when it failed. A read asked for while one runs makes one more after it. */
export class Reader<T extends { state: string; detail: string | null }> {
  /** The last value read, or null before the first. */
  value: T | null = null;
  /** The last read's error, null once a read succeeds. */
  error: string | null = null;
  /** No read has finished yet. */
  loading = true;

  #ask: () => Promise<ApiResult>;
  #parse: (data: unknown) => T | null;
  #onChange: () => void;
  #running: Promise<void> | null = null;
  #again = false;
  #closed = false;

  constructor(ask: () => Promise<ApiResult>, parse: (data: unknown) => T | null, onChange: () => void) {
    this.#ask = ask;
    this.#parse = parse;
    this.#onChange = onChange;
  }

  close(): void {
    this.#closed = true;
  }

  refresh(): Promise<void> {
    if (this.#running !== null) {
      this.#again = true;
      return this.#running;
    }
    this.#running = (async () => {
      try {
        do {
          this.#again = false;
          await this.#once();
        } while (this.#again && !this.#closed);
      } finally {
        this.#running = null;
        if (!this.#closed) this.#onChange();
      }
    })();
    return this.#running;
  }

  async #once(): Promise<void> {
    let result: ApiResult;
    try {
      result = await this.#ask();
    } catch {
      result = { status: 0, data: null };
    }
    if (this.#closed) return;
    const read = readOf(result, this.#parse);
    this.loading = false;
    if (read.ok) {
      this.value = read.value;
      this.error = null;
    } else {
      this.error = read.error;
      // A Door or a list that answered `error` says so in place of what it held.
      if (result.status === 200) this.value = null;
    }
  }
}

/** What a group draws of its read: nothing yet, `Reading…`, its error, or its value. */
export type GroupState<T> =
  | { kind: "waiting" }
  | { kind: "reading" }
  | { kind: "error"; error: string }
  | { kind: "value"; value: T };

export function groupState<T>(read: { value: T | null; error: string | null; loading: boolean },
                              waitedMs: number): GroupState<T> {
  if (read.error !== null) return { kind: "error", error: read.error };
  if (read.value !== null) return { kind: "value", value: read.value };
  return waitedMs >= READING_AFTER_MS ? { kind: "reading" } : { kind: "waiting" };
}

/** The groups the page draws, in their order, of the ones it has: none but the Door while
 * the Door's line says this page reads another Moxi home, and the Door alone while it is
 * off, nobody answers and nothing was ever signed in. */
export function shownGroups(has: readonly GroupKey[], { elsewhere, offAlone }: { elsewhere: boolean;
                                                                                offAlone: boolean }): GroupKey[] {
  const keys = GROUPS.map((group) => group.key).filter((key) => has.includes(key));
  return elsewhere || offAlone ? keys.filter((key) => key === "door") : keys;
}

/** A group's title. */
export function titleOf(key: GroupKey): string {
  return GROUPS.find((group) => group.key === key)?.title ?? key;
}
