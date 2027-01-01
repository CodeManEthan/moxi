// The group at the foot of the list: the older sessions that only a folder kept for old
// ones holds (a backup, a second disk), as `/api/archived` answers them. Worked out with no
// DOM, no Lit and no request of its own, so the Node tests can drive it; the list element
// (`list-view.ts`) holds an `OlderReader`, hands it the shell's `api` and draws `olderView`.
//
// The group is asked after each list answer, never before the list's first, and the list
// never waits for it or fails with it. A 404 means the page server has no such route: then
// there is no group. An answer has no `today` or `home`: those are the list's. The page's
// own words never call these sessions archived; the group says where they are kept.

import { OLDER_GROUP } from "./address.ts";
import { fmtCount } from "./views.ts";
import { parseArchived } from "./list-feed.ts";
import type { ArchivedAnswer, ListRow, OlderFolder } from "./list-feed.ts";
import { refusedText } from "./feed.ts";
import {
  dateWords, filterKeys, folderWords, HIDE, isFiltered, keyOf, moreLine, NOT_RUNNING, pathOf, rowView, sameRow, SHOW,
  subagentsLead, timeWords,
} from "./list.ts";
import type { LineView, ListState, ProgramView, Query, RowView } from "./list.ts";
import type { ApiResult, Times } from "/m/ui/client.js";

/** The group's key: its `data-group`, and its name in the address. */
export const OLDER = OLDER_GROUP;
export const OLDER_LABEL = "Older sessions";
/** The State cell's words for a file the system marks as not on this disk. */
export const NOT_DOWNLOADED = "not downloaded";
export const OLDER_EMPTY = "No sessions beyond the ones in the list above";

// -- the requests ---------------------------------------------------------------------------

/** One read past the group's first answer: its next rows, or its program sessions. */
export interface OlderRead {
  kind: "main" | "program";
  /** The place to read from; null for the program sessions from their start. */
  before: string | null;
  /** How many pages to read, this one counted. */
  pages: number;
}

/** `/api/archived`'s request: the list's filters, the kind and the place. */
export function olderPath(query: Query, { kind = "main", before = null }:
                          { kind?: "main" | "program"; before?: string | null } = {}): string {
  const keys = new URLSearchParams({ archived: "1" });
  if (kind === "program") keys.set("kind", "program");
  if (before !== null) keys.set("before", before);
  for (const [key, value] of filterKeys(query)) keys.set(key, value);
  return pathOf("api/archived", keys);
}

/** A query as the group compares it. */
export const queryText = (query: Query): string => olderPath(query);

// -- the kept group -------------------------------------------------------------------------

/** The sessions a program started, behind their line. */
export interface OlderProgram {
  count: number;
  open: boolean;
  rows: ListRow[];
  before: string | null;
  pages: number;
}

/** The group as the page keeps it between reads. */
export interface OlderState {
  query: Query;
  /** The sessions started in a terminal, or whose record doesn't say. */
  count: number;
  oldest: number | null;
  rows: ListRow[];
  before: string | null;
  /** How many pages were read after the first answer's. */
  pages: number;
  compressed: number;
  program: OlderProgram;
  folders: OlderFolder[];
  /** `Show` on the closed line was pressed. */
  open: boolean;
}

const closedProgram = (count: number): OlderProgram => ({ count, open: false, rows: [], before: null, pages: 0 });

/**
 * The kept group after a newer answer, and the reads that bring it back to the depth it
 * was opened to. Rows read past the first page stand while the count and the first row
 * are the answer's; otherwise they are read again. An opened program line stays open
 * and is read again unless its count is the same. An opened group stays open, also
 * under another query.
 */
export function takeOlder(kept: OlderState | null, answer: ArchivedAnswer, query: Query): { state: OlderState; reads: OlderRead[] } {
  const same = kept !== null && queryText(kept.query) === queryText(query) ? kept : null;
  const reads: OlderRead[] = [];
  const state: OlderState = {
    query, count: answer.count, oldest: answer.oldest, rows: answer.rows, before: answer.before, pages: 0,
    compressed: answer.compressed, program: closedProgram(answer.program.count), folders: answer.folders,
    open: kept?.open ?? false,
  };
  if (same !== null && same.pages > 0) {
    if (same.count === state.count && sameRow(same.rows[0], state.rows[0])) {
      const fresh = new Set(state.rows.map(keyOf));
      state.rows = [...state.rows, ...same.rows.filter((row) => !fresh.has(keyOf(row)))];
      state.before = same.before;
      state.pages = same.pages;
    } else if (state.before !== null) {
      reads.push({ kind: "main", before: state.before, pages: same.pages });
    }
  }
  const program = same?.program ?? (kept?.program.open === true ? kept.program : null);
  if (program !== null && program.open && state.program.count > 0) {
    if (same !== null && program.count === state.program.count && program.rows.length > 0) {
      state.program = { ...program };
    } else {
      state.program = { ...state.program, open: true };
      reads.push({ kind: "program", before: null, pages: Math.max(1, program.pages) });
    }
  }
  return { state, reads };
}

/** The group after the answer to `read`, and the read that follows it. An answer from a
 * place the group has moved on from, or for a line no longer open, changes nothing. */
export function addOlder(state: OlderState, read: OlderRead, answer: ArchivedAnswer): { state: OlderState; next: OlderRead | null } {
  const same = { state, next: null };
  const seen = new Set([...state.rows, ...state.program.rows].map(keyOf));
  const unseen = answer.rows.filter((row) => !seen.has(keyOf(row)));
  const following = (before: string | null): OlderRead | null =>
    read.pages > 1 && before !== null ? { ...read, before, pages: read.pages - 1 } : null;
  if (read.kind === "program") {
    const program = state.program;
    if (!program.open) return same;
    if (read.before === null) {
      const others = new Set(state.rows.map(keyOf));
      const rows = answer.rows.filter((row) => !others.has(keyOf(row)));
      return { state: { ...state, program: { ...program, rows, before: answer.before, pages: 1 } }, next: following(answer.before) };
    }
    if (read.before !== program.before) return same;
    return {
      state: { ...state, program: { ...program, rows: [...program.rows, ...unseen], before: answer.before, pages: program.pages + 1 } },
      next: following(answer.before),
    };
  }
  if (read.before === null || read.before !== state.before) return same;
  return { state: { ...state, rows: [...state.rows, ...unseen], before: answer.before, pages: state.pages + 1 },
           next: following(answer.before) };
}

/** The closed line's `Show`: the group opened; with only program sessions, their line
 * opened too, and the read of its first rows. */
export function openOlder(state: OlderState): { state: OlderState; read: OlderRead | null } {
  const opened = { ...state, open: true };
  if (state.count > 0 || state.program.count <= 0 || state.program.open) return { state: opened, read: null };
  return { state: { ...opened, program: { ...closedProgram(state.program.count), open: true } },
           read: { kind: "program", before: null, pages: 1 } };
}

/** The program line's `Show` or `Hide`. */
export function toggleOlderProgram(state: OlderState): { state: OlderState; read: OlderRead | null } {
  const program = state.program;
  if (program.count <= 0) return { state, read: null };
  if (program.open) return { state: { ...state, program: closedProgram(program.count) }, read: null };
  return { state: { ...state, program: { ...closedProgram(program.count), open: true } },
           read: { kind: "program", before: null, pages: 1 } };
}

// -- the reader -----------------------------------------------------------------------------

export interface OlderOptions {
  /** Reads one of sessions' routes; the list's own read, which asks for prompt matches
   * as it does for the list (`readWithTyped`). */
  read: (path: string) => Promise<ApiResult>;
  /** Called after each change of what the reader holds. */
  onChange: () => void;
}

/**
 * The group's reads. `ask` follows each list answer, with the list's query; the other
 * calls are the user's. An answer to an older ask, or to a read made before the latest
 * answer was taken, changes nothing.
 */
export class OlderReader {
  state: OlderState | null = null;
  /** The first ask has finished, whatever it answered. */
  answered = false;
  /** The page server has no such route (a 404): there is no group. */
  absent = false;
  /** The route's own sentence when it refused (a 422); the rows drawn stay. */
  refused: string | null = null;

  #read: (path: string) => Promise<ApiResult>;
  #onChange: () => void;
  #asks = 0;
  /** The query of the newest ask while it runs; null when none runs. */
  #asking: string | null = null;
  /** The query of the last ask that finished, whatever it answered. */
  #answered: string | null = null;
  /** Reads past the first answer, waiting or running. */
  #pending = 0;
  #taken = 0;
  #queue: Promise<void> = Promise.resolve();
  #closed = false;

  constructor({ read, onChange }: OlderOptions) {
    this.#read = read;
    this.#onChange = onChange;
  }

  close(): void {
    this.#closed = true;
  }

  /** How many answers to its asks it has taken: a newer one has the opened rows it shows
   * changed read again. */
  get taken(): number {
    return this.#taken;
  }

  /** Whether a read past the first answer is waiting or running. */
  get reading(): boolean {
    return this.#pending > 0;
  }

  /** Whether an ask for `query` runs now. */
  asking(query: Query): boolean {
    return this.#asking === queryText(query);
  }

  /** Whether the group shown answers `query` and no newer ask runs: what it shows is of
   * that query. A 404 answers every query. */
  answers(query: Query): boolean {
    return this.#asking === null && (this.absent || this.#answered === queryText(query));
  }

  /** Whether an ask for `query` has had its answer, a newer ask for the same query running
   * or not: the list's empty states wait for a query's first answer alone, so a later read
   * that runs long changes nothing on the page. A 404 answers every query. */
  hasAnswered(query: Query): boolean {
    return this.absent || this.#answered === queryText(query);
  }

  /** Asks the group for `query`: the query of the list answer just taken, or one the
   * user just set. An ask for the query of the ask that runs is not made twice. */
  async ask(query: Query): Promise<void> {
    const text = queryText(query);
    if (this.#asking === text) return;
    const asked = ++this.#asks;
    this.#asking = text;
    let answer: ApiResult;
    try {
      answer = await this.#read(olderPath(query));
    } catch {
      answer = { status: 0, data: null } as ApiResult;
    }
    if (this.#closed || asked !== this.#asks) return;
    this.#asking = null;
    this.#answered = text;
    this.answered = true;
    const value = answer.status === 200 ? parseArchived(answer.data) : null;
    if (value !== null) {
      const { state, reads } = takeOlder(this.state, value, query);
      this.state = state;
      this.absent = false;
      this.refused = null;
      this.#taken += 1;
      for (const read of reads) this.#queueRead(read);
    } else if (answer.status === 404) {
      this.absent = true;
      this.state = null;
    } else if (answer.status === 422) {
      this.refused = refusedText(answer.data);
    }
    this.#onChange();
  }

  /** The closed line's `Show`. */
  open(): void {
    if (this.state === null) return;
    const { state, read } = openOlder(this.state);
    this.state = state;
    this.#queueRead(read);
    this.#onChange();
  }

  /** `N more` and its `Show`. */
  showMore(): void {
    if (this.state === null || this.state.before === null) return;
    this.#queueRead({ kind: "main", before: this.state.before, pages: 1 });
    this.#onChange();
  }

  /** The program line's `Show` or `Hide`. */
  toggleProgram(): void {
    if (this.state === null) return;
    const { state, read } = toggleOlderProgram(this.state);
    this.state = state;
    this.#queueRead(read);
    this.#onChange();
  }

  /** `N more` under the opened program sessions. */
  showMoreProgram(): void {
    const program = this.state?.program ?? null;
    if (program === null || !program.open || program.before === null) return;
    this.#queueRead({ kind: "program", before: program.before, pages: 1 });
    this.#onChange();
  }

  #queueRead(read: OlderRead | null): void {
    if (read === null) return;
    const taken = this.#taken;
    this.#pending += 1;
    this.#queue = this.#queue.then(() => this.#more(read, taken)).finally(() => {
      this.#pending -= 1;
      if (this.#pending === 0 && !this.#closed) this.#onChange();
    });
  }

  async #more(first: OlderRead, taken: number): Promise<void> {
    let read: OlderRead | null = first;
    while (read !== null && !this.#closed) {
      const state = this.state;
      if (state === null || taken !== this.#taken) return;
      let answer: ApiResult;
      try {
        answer = await this.#read(olderPath(state.query, read));
      } catch {
        return;
      }
      const value = answer.status === 200 ? parseArchived(answer.data) : null;
      if (this.#closed || this.state === null || taken !== this.#taken) return;
      if (value === null) {
        if (answer.status === 422) this.refused = refusedText(answer.data);
        this.#onChange();
        return;
      }
      const added = addOlder(this.state, read, value);
      this.state = added.state;
      read = added.next;
      this.#onChange();
    }
  }
}

// -- the depth ------------------------------------------------------------------------------

/** How far the group was opened, as the address holds it: `more` counts the closed line's
 * `Show` and each `N more` read after it (in a find, where the group stands open, the reads
 * alone); `program` the pages of its opened program line. */
export function olderDepth(state: OlderState | null): { more: number; program: number } {
  if (state === null) return { more: 0, program: 0 };
  const opened = state.query.find !== null ? 0 : state.open ? 1 : 0;
  return {
    more: state.query.find !== null || state.open ? opened + state.pages : 0,
    program: state.program.open ? Math.max(1, state.program.pages) : 0,
  };
}

/** The restore's next act toward `more` and `program` pages of the group: open it, read
 * its next rows, open its program line or read their next. Null when it is at the depth,
 * at its end, or has no session to show. */
export function olderStep(state: OlderState | null, more: number, program: number)
  : "open" | "more" | "program" | "program-more" | null {
  if (state === null || state.folders.length === 0 || state.count + state.program.count === 0) return null;
  const find = state.query.find !== null;
  const depth = olderDepth(state);
  if ((more > 0 || program > 0) && !find && !state.open) return "open";
  if (more > depth.more && state.before !== null && state.count > 0) return "more";
  if (program > 0 && state.program.count > 0) {
    if (!state.program.open) return "program";
    if (state.program.pages > 0 && state.program.pages < program && state.program.before !== null) return "program-more";
  }
  return null;
}

// -- the drawing ----------------------------------------------------------------------------

/** One dim line under the group: what its folders are doing. */
export interface OlderLine {
  /** `reading`, `offline`, `unread`, `compressed` or `empty`. */
  key: string;
  text: string;
}

/** The group as it is drawn: its heading, the closed line or the rows, and its lines. */
export interface OlderView {
  /** `Older sessions, kept in ~/old`, or `kept in 2 other folders`. */
  label: string;
  /** The heading's count: its sessions of both kinds; null with none. */
  count: number | null;
  /** The opened group's note with two folders or more: `in ~/old and E:\old`. */
  note: string | null;
  /** The closed line, `1,204 sessions, back to Jun 3` and `Show`; null once it is open. */
  closed: LineView | null;
  rows: RowView[];
  more: LineView | null;
  program: ProgramView | null;
  lines: OlderLine[];
  /** The route's own sentence when it refused, at the group's foot. */
  refused: string | null;
}

const counted = (n: number, one: string, many: string): string => `${fmtCount(n)} ${n === 1 ? one : many}`;

/** `a`, `a and b`, `a, b and c`. */
function joined(words: string[]): string {
  return words.length <= 1 ? (words[0] ?? "") : `${words.slice(0, -1).join(", ")} and ${words[words.length - 1]}`;
}

/** A folder and its harnesses' entries: the same path under two harnesses is one folder. */
interface Place {
  root: string;
  entries: OlderFolder[];
  /** Its sessions under the filters; null where an older server gave no count. */
  count: number | null;
}

function placesOf(folders: OlderFolder[]): Place[] {
  const places: Place[] = [];
  for (const folder of folders) {
    let place = places.find((one) => one.root === folder.root);
    if (place === undefined) {
      place = { root: folder.root, entries: [], count: 0 };
      places.push(place);
    }
    place.entries.push(folder);
    place.count = place.count === null || typeof folder.count !== "number" ? null : place.count + folder.count;
  }
  return places;
}

/** The folders the group names: those that hold sessions of it, or every folder set up
 * when none does or a count is missing. */
function namedOf(places: Place[]): Place[] {
  if (places.some((place) => place.count === null)) return places;
  const holding = places.filter((place) => (place.count ?? 0) > 0);
  return holding.length > 0 ? holding : places;
}

function linesOf(state: OlderState, places: Place[], words: (root: string) => string, list: ListState,
                 times: Times): OlderLine[] {
  const lines: OlderLine[] = [];
  const first = places.filter((place) => place.entries.some((entry) => entry.state === "reading" && entry.at === null));
  if (first.length > 0) {
    const read = first.reduce((sum, place) => sum + place.entries.reduce((n, entry) => n + entry.read, 0), 0);
    lines.push({ key: "reading", text: `Reading the ${first.length > 1 ? "folders" : "folder"}, ${counted(read, "file", "files")} so far` });
  }
  for (const place of places) {
    if (first.includes(place) || !place.entries.some((entry) => entry.state === "offline")) continue;
    const ats = place.entries.map((entry) => entry.at).filter((at): at is number => at !== null);
    const where = words(place.root);
    lines.push({ key: "offline", text: ats.length > 0
      ? `${where} isn't answering; its sessions are listed as they were on ${dateWords(times.day(Math.max(...ats)), list.today, times)}`
      : `${where} isn't answering, so its sessions can't be listed yet` });
  }
  for (const place of places) {
    const parts = place.entries.reduce((sum, entry) => sum + entry.unreadable, 0);
    if (parts > 0) lines.push({ key: "unread", text: `Moxi couldn't read ${counted(parts, "part", "parts")} of ${words(place.root)}` });
  }
  if (state.compressed > 0) {
    lines.push({ key: "compressed", text: state.compressed === 1 ? "1 Codex session there is compressed and not listed"
      : `${fmtCount(state.compressed)} Codex sessions there are compressed and not listed` });
  }
  if (lines.length === 0 && !isFiltered(state.query) && state.count === 0 && state.program.count === 0
      && state.folders.every((entry) => entry.state === "ready" && entry.unreadable === 0)) {
    lines.push({ key: "empty", text: OLDER_EMPTY });
  }
  return lines;
}

/** The keys of the sessions the list itself shows. */
function listKeys(list: ListState): Set<string> {
  const keys = new Set<string>();
  for (const group of list.groups) {
    for (const row of group.rows) keys.add(keyOf(row));
    for (const row of group.program?.rows ?? []) keys.add(keyOf(row));
  }
  return keys;
}

/** What `held_in` says of a row the group's route gives: a folder kept for older sessions
 * holds it. Its session is read with the older sessions' key. */
export const OLDER_HELD = "archive";

/** The group's row for `key` (`<harness>/<session>`), among its rows or its program
 * sessions' rows; null when it holds none. */
export function olderShown(state: OlderState | null, key: string): ListRow | null {
  if (state === null) return null;
  return [...state.rows, ...state.program.rows].find((row) => keyOf(row) === key) ?? null;
}

/** A row of the group: the list's own, its time the session's last change (no prompt is
 * read here), `not downloaded` after `not running in Moxi`, and no cache fact. It opens in
 * place as the list's rows do, and its read carries the older sessions' key. */
export function olderRow(row: ListRow, list: ListState, times: Times): RowView {
  const today = list.today;
  const view = rowView(row, today, today, list.opened.includes(keyOf(row)), times, list.query.find);
  const words = [NOT_RUNNING, row.not_downloaded === true ? NOT_DOWNLOADED : null, subagentsLead(row)]
    .filter((word): word is string => word !== null).join(" · ");
  return {
    ...view,
    time: typeof row.changed === "number" ? timeWords(row.changed, today, today, times) : null,
    state: { ...view.state, words },
  };
}

/**
 * The group as it is drawn, beside the list `list`; null where nothing of it is drawn: no
 * answer, no route, no folder set up, or a filter or the find leaves none of its sessions.
 *
 * The heading says where the sessions are kept, by the folder's path as the setting has
 * it (a folder under home with `~`), or how many folders hold them. Closed, the group is
 * one line, `1,204 sessions, back to Jun 3`, which names the folders when there are two or
 * more; with only program sessions it is their line. A find opens it. Opened, its rows are
 * the list's own, 30 then `Show`, and its last line is that of the sessions a program
 * started. A session the list shows is never drawn here too. Its lines stand under the
 * closed line as under the rows.
 */
export function olderView(reader: Pick<OlderReader, "state" | "refused" | "absent">, list: ListState,
                          { times }: { times: Times }): OlderView | null {
  const state = reader.state;
  if (reader.absent || state === null || state.folders.length === 0) return null;
  const total = state.count + state.program.count;
  if (isFiltered(state.query) && total === 0) return null;
  const words = (root: string): string => folderWords(root, list.home);
  const places = placesOf(state.folders);
  const named = namedOf(places);
  const lines = linesOf(state, places, words, list, times);
  if (total === 0 && lines.length === 0 && reader.refused === null) return null;
  const label = named.length === 1 ? `${OLDER_LABEL}, kept in ${words(named[0].root)}`
    : `${OLDER_LABEL}, kept in ${fmtCount(named.length)} other folders`;
  const where = named.length > 1 ? `in ${joined(named.map((place) => words(place.root)))}` : null;
  const open = state.open || state.query.find !== null;
  const view: OlderView = { label, count: total > 0 ? total : null, note: null, closed: null, rows: [], more: null,
                            program: null, lines, refused: reader.refused };
  if (!open) {
    const today = list.today;
    const back = state.oldest !== null ? `, back to ${dateWords(times.day(state.oldest), today, times)}` : "";
    if (state.count > 0) {
      view.closed = { text: `${counted(state.count, "session", "sessions")}${back}${where !== null ? `, ${where}` : ""}`, act: SHOW };
    } else if (state.program.count > 0) {
      view.closed = { text: `${fmtCount(state.program.count)} started by a program${where !== null ? `, ${where}` : ""}`, act: SHOW };
    }
    return view;
  }
  const taken = listKeys(list);
  const free = (row: ListRow): boolean => !taken.has(keyOf(row));
  view.note = total > 0 ? where : null;
  view.rows = state.rows.filter(free).map((row) => olderRow(row, list, times));
  view.more = moreLine(state.count, state.rows.length, state.before);
  const program = state.program;
  if (program.count > 0) {
    view.program = {
      text: `${fmtCount(program.count)} started by a program`,
      act: program.open ? HIDE : SHOW,
      open: program.open,
      rows: program.open ? program.rows.filter(free).map((row) => olderRow(row, list, times)) : [],
      more: program.open ? moreLine(program.count, program.rows.length, program.before) : null,
    };
  }
  return view;
}

/** Whether the group has sessions to show beside `list`: the list's empty states then
 * give way to it. */
export function olderHolds(reader: Pick<OlderReader, "state" | "refused" | "absent">, list: ListState, times: Times): boolean {
  const view = olderView(reader, list, { times });
  return view !== null && (view.count ?? 0) > 0;
}
