// Which rows of the Sessions list carry the pin control, worked out with no DOM so the
// Node tests can drive it. The list's view places ui's `<moxi-ui-pin>` on a row the
// model gives a key, and places nothing of its own.
//
// The launcher's session pin is keyed `<harness>/<session id>` (`pinKey`), the form its
// session-pin component declares, and its kind is `session`. Sessions does not import
// the launcher: this is the one place that form is written.
//
// A running launch holds its session, which the list already reads from `/api/running`,
// so that row adds no further read. A row that is not running has the control when a
// launch holds its session. `/api/sessions?limit=200&with_session=true` says so, newest
// first, and the next page is asked with `before` (the page's oldest `created_at`) only
// while a full page leaves a shown row whose launch could be on an older page. A session
// started by hand is in neither read, so its row has no control. With the launcher not
// installed, or through the gateway, nothing is read and no row has a key.

/** The pin kind the launcher announces for a session. */
export const PIN_KIND = "session";
/** How many past sessions one page of the read asks for. Launcher's route caps a page here. */
export const LAUNCHED_LIMIT = 200;
/** Pages one walk will read before it stops, so a log of unmatched rows cannot run on. */
export const PIN_PAGE_CAP = 1000;
/** The launch record can predate the transcript, especially when the harness starts
 * slowly or the two clocks disagree. */
const LAUNCH_LEAD_S = 24 * 60 * 60;

/** A session's pin key, `<harness>/<session id>`, as the launcher's session pin declares it. */
export function pinKey(harness: string, session: string): string {
  return `${harness}/${session}`;
}

/** The past-sessions page the list reads. `before` asks the next older page. */
export function launchedPath(before: string | null = null): string {
  const query = new URLSearchParams({ limit: String(LAUNCHED_LIMIT), with_session: "true" });
  if (before !== null && before !== "") query.set("before", before);
  return `api/sessions?${query}`;
}

/** One page of launches that hold a session. */
export interface LaunchedPage {
  /** Pin keys of the entries that name a harness and a session id. */
  keys: string[];
  /** The page's oldest `created_at`, which the next page asks as `before`; null when the
   * page names none, so the walk cannot go on. */
  before: string | null;
  /** Whether the page held `LAUNCHED_LIMIT` entries, so another page may follow. */
  full: boolean;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/** Launcher's answer to `launchedPath`, or null when it is not a page of sessions. */
export function parseLaunched(answer: { status: number; data: unknown }): LaunchedPage | null {
  if (answer.status !== 200 || !isRecord(answer.data)) return null;
  if (answer.data.state !== "up" || !Array.isArray(answer.data.sessions)) return null;
  const sessions = answer.data.sessions;
  const keys: string[] = [];
  for (const item of sessions) {
    if (!isRecord(item)) continue;
    const harness = typeof item.harness === "string" ? item.harness : "";
    const session = typeof item.session_id === "string" ? item.session_id : "";
    if (harness !== "" && session !== "") keys.push(pinKey(harness, session));
  }
  const last = sessions.at(-1);
  const before = isRecord(last) && typeof last.created_at === "string" && last.created_at !== ""
    ? last.created_at : null;
  return { keys, before, full: sessions.length >= LAUNCHED_LIMIT };
}

/** The pin keys of the running launches that already have a session id. */
export function runningPins(entries: readonly { harness: string; session_id: string | null }[]): Set<string> {
  const keys = new Set<string>();
  for (const entry of entries) {
    if (entry.session_id !== null && entry.session_id !== "") keys.add(pinKey(entry.harness, entry.session_id));
  }
  return keys;
}

/** The pin key a drawn row carries, or null when it has none. A running launch holds its
 * session whether or not the past-sessions read has listed it yet. */
export function pinFor(
  row: { harness: string; session: string },
  { launcher, running, launched }: {
    launcher: boolean;
    running: ReadonlySet<string>;
    launched: ReadonlySet<string>;
  },
): string | null {
  if (!launcher || row.session === "") return null;
  const key = pinKey(row.harness, row.session);
  return running.has(key) || launched.has(key) ? key : null;
}

/** How far a walk of the past sessions has read. */
export interface PinWalk {
  held: Set<string>;
  before: string | null;
  /** A short page, or a page whose cursor cannot advance, has been read. */
  done: boolean;
}

/** Whether an older page could still match a shown row. With no usable start or cursor
 * time, the date comparison cannot rule out a match. */
export function readAnother(
  rows: readonly { harness: string; session: string; started: number | null }[],
  running: ReadonlySet<string>,
  walk: PinWalk,
): boolean {
  if (walk.done) return false;
  const before = walk.before === null ? NaN : Date.parse(walk.before) / 1000;
  return rows.some((row) => {
    if (row.session === "") return false;
    const key = pinKey(row.harness, row.session);
    if (running.has(key) || walk.held.has(key)) return false;
    return row.started === null || !Number.isFinite(before) || before >= row.started - LAUNCH_LEAD_S;
  });
}

/** Add a past-sessions page to the walk. A short page or a cursor that cannot advance
 * ends the walk. */
export function takePage(walk: PinWalk, page: LaunchedPage): void {
  for (const key of page.keys) walk.held.add(key);
  const advances = page.before !== null && page.before !== walk.before;
  walk.done = !page.full || !advances;
  if (advances) walk.before = page.before;
}
