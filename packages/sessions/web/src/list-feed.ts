// The answers of the five routes the list reads, typed once, and each one's check before
// it is drawn. The shapes are the routes' own, as sessions' page server declares them
// (`moxi_sessions/page.py`, "The list"). A time is epoch seconds; null stands for a fact
// that was not read, never for zero or an empty text. No DOM, no Lit and no request here:
// a `Feed` reads a route with one of these checks as its `parse`.

import { SHAPE } from "./feed.ts";
import { setHarnessNames } from "./harness-names.ts";
import type { ApiResult } from "/m/ui/client.js";

/** Ask for prompt matches. An older server refuses the key before handling the read. */
export async function readWithTyped(read: (path: string) => Promise<ApiResult>, path: string): Promise<ApiResult> {
  const answer = await read(`${path}${path.includes("?") ? "&" : "?"}typed=1`);
  return answer.status === 400 && isTable(answer.data) && answer.data.error === "unknown key: typed"
    ? read(path) : answer;
}

/** `{at, who, text}`: the newest thing said in a session's last turn, whoever said it.
 * The list draws no line from it. */
export interface Said {
  at: number | null;
  /** `you`, `agent` or null. */
  who: string | null;
  text: string | null;
}

/** `{at, text, truncated}`: one message, its text cut by the page server at 64 KiB. */
export interface Message {
  at: number | null;
  text: string | null;
  truncated: boolean;
}

/** One session of a list. */
export interface ListRow {
  harness: string;
  session: string;
  path: string | null;
  /** The last change; null for an OpenCode row without one. */
  changed: number | null;
  size: number | null;
  /** How many subagents; null where they could not be listed. */
  subagents: number | null;
  folder: string | null;
  started: number | null;
  /** True where the record says a program started the session, false where it says a
   * person did (a Claude Code head that was read), else null. */
  by_program: boolean | null;
  /** A name typed for the session in its harness, else null. */
  name: string | null;
  title?: string | null;
  app?: string | null;
  model: string | null;
  activity: Said | null;
  /** The newest message of the whole session that its record marks as typed, else null. */
  prompt: Message | null;
  /** The newest matching prompt, cut by the server. Absent from an older server. */
  typed?: { at: number | null; text: string | null } | null;
  /** A session not started by a program that changed within the recent setting of `now`. */
  recent: boolean;
  /** The key of the project that holds the session's folder; null where none does, the
   * folder was not read, or projects did not answer. Absent from an older server. */
  project?: string | null;
  /** The kind of root holding this session (`live`, `cowork`, `cloud`, `uploaded`,
   * `archive`). Absent from an older server, where it reads as `live`. */
  held_in?: string;
  /** True for a stored copy of a cloud Claude Code session. Absent from an older server. */
  is_cloud?: boolean;
  /** A stored copy's claude.ai/code link; null on every other row. Absent from an older
   * server. */
  link?: string | null;
  /** `/api/archived`: the file is marked as not on this disk. Absent from every other route. */
  not_downloaded?: boolean;
}

/** One group of a list. Every group has `key`, `count` and `before`; `recent`, a day and
 * `found` and `typed` have `rows`; a day has `program`; `earlier` has `oldest`. */
export interface Group {
  /** `recent`, `found`, `typed`, `earlier`, `undated`, or a day as `YYYY-MM-DD`. */
  key: string;
  /** The sessions started in a terminal (`recent`, a day); of both kinds (`found`,
   * `typed`, `earlier`). */
  count: number;
  /** The place to ask `/api/more` from; null when `rows` holds the whole group. */
  before: string | null;
  rows?: ListRow[];
  /** A day's sessions that a program started: how many. */
  program?: { count: number };
  /** `earlier`: the oldest change among its sessions. */
  oldest?: number | null;
}

/** A harness whose root was not read whole. With a `reason`, the root could not be listed
 * and `parts` is null; with `parts`, the root was listed but that many of its folders or
 * files were not, and the counts are short by their sessions. */
export interface Root {
  harness: string;
  root: string | null;
  reason: string | null;
  parts: number | null;
}

/** `/api/list`. */
export interface ListAnswer {
  shape: number;
  /** The time the answer was cut at; sent back as `now` with every `/api/more`. */
  now: number;
  /** The server's local date, `YYYY-MM-DD`. */
  today: string;
  /** The home folder of the account the page server runs as; null when it has none. */
  home: string | null;
  /** The sessions before the filters, and after them; both of both kinds. */
  all: number;
  total: number;
  unreadable: number | null;
  roots: Root[];
  harnesses: { harness: string; count: number }[];
  groups: Group[];
  finds_typed?: boolean;
  typed_late?: boolean;
}

/** `/api/more`: `group`, `kind` and `rows` for `recent`, a day, `found` and `typed`; `groups` and
 * `left` for `earlier`; `before` in both. The keys of the other form are absent. */
export interface MoreAnswer {
  shape: number;
  before: string | null;
  group?: string;
  /** `main`, `program`, or null for `found` and `typed`. */
  kind?: string | null;
  rows?: ListRow[];
  groups?: Group[];
  /** How many sessions remain in `earlier` after `groups`. */
  left?: number;
  typed_late?: boolean;
}

/** One folder kept for older sessions, as `/api/archived` reports it: each harness that
 * names the folder has an entry of its own. */
export interface OlderFolder {
  root: string;
  harness: string;
  /** `reading` (a walk runs), `ready` or `offline`. */
  state: string;
  reason: string | null;
  /** The files the running walk has read so far. */
  read: number;
  /** When its last walk finished; null before the first. */
  at: number | null;
  /** The parts of it that couldn't be read. */
  unreadable: number;
  /** The sessions of both kinds it gives under the request's filters. Absent from an
   * older server. */
  count?: number;
}

/** `/api/archived`: the older sessions of the query, the first 30 of the asked kind
 * newest first, and each folder's progress. It has no `shape`, `today` or `home`: those
 * are the list's. */
export interface ArchivedAnswer {
  /** The sessions of the asked kind (started in a terminal, unless `kind=program`). */
  count: number;
  oldest: number | null;
  rows: ListRow[];
  before: string | null;
  /** The Codex sessions there that are compressed and not listed. */
  compressed: number;
  /** The sessions there a program started. */
  program: { count: number };
  folders: OlderFolder[];
  typed_late?: boolean;
}

/** One subagent of an opened session. */
export interface SessionSubagent {
  description: string | null;
  agent_type: string | null;
  started: number | null;
  last_at: number | null;
  last: string | null;
}

/** `/api/session`: a row, and what an opened session shows under it. */
export interface SessionAnswer extends Omit<ListRow, "subagents" | "typed"> {
  shape: number;
  /** The model's newest message when no user message follows it, else null. */
  reply: Message | null;
  /** The 8 that changed last, newest first; null when they could not be listed. */
  subagents: SessionSubagent[] | null;
  /** How many were not listed. */
  more: number | null;
  /** The harness's command for picking the session up again, and the folder to run it in
   * (null where it runs anywhere); null for a harness with no command. */
  resume: { command: string; folder: string | null } | null;
  /** The server's local date, `YYYY-MM-DD`, as the list's. */
  today: string;
  /** The home folder of the account the page server runs as; null when it has none. */
  home: string | null;
  /** How many messages of the whole session a person wrote; null where the harness marks
   * none, and from an older server. */
  prompts: number | null;
  /** The folder kept for older sessions that the session was read from; absent for a
   * session a live folder holds, and from an older server. */
  archive_root?: string;
}

/** One project the listed sessions ran in, as `/api/folders` gives it. */
export interface ProjectCount {
  key: string;
  count: number;
  changed: number | null;
}

/** `/api/folders`: the folders the listed sessions ran in, newest change first, and the
 * projects that hold them. */
export interface FoldersAnswer {
  shape: number;
  folders: { folder: string; count: number; changed: number | null }[];
  /** How many folders were left off. */
  more: number;
  /** Every project that holds one of those folders, newest change first; null when
   * projects did not answer, `projects_detail` then saying why. */
  projects: ProjectCount[] | null;
  projects_detail: string | null;
  typed_late?: boolean;
}

const isList = (value: unknown): value is unknown[] => Array.isArray(value);
const isTable = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);
const isText = (value: unknown): value is string => typeof value === "string";
const isOptionalBool = (value: unknown): boolean => value === undefined || typeof value === "boolean";
const isNumber = (value: unknown): value is number => typeof value === "number" && Number.isFinite(value);
const orNull = (value: unknown, is: (value: unknown) => boolean): boolean =>
  value === null || value === undefined || is(value);

function isMessage(value: unknown): boolean {
  return isTable(value) && orNull(value.at, isNumber) && orNull(value.text, isText);
}

/** A row the list can draw: it is named by a harness and an id, and each fact it has is
 * of the type the model reads. */
function isRow(value: unknown): boolean {
  if (!isTable(value) || !isText(value.harness) || !isText(value.session)) return false;
  return orNull(value.changed, isNumber) && orNull(value.started, isNumber) && orNull(value.subagents, isNumber)
    && orNull(value.folder, isText) && orNull(value.name, isText) && orNull(value.prompt, isMessage)
    && orNull(value.typed, isMessage)
    && orNull(value.project, isText) && orNull(value.held_in, isText) && orNull(value.link, isText)
    && orNull(value.is_cloud, (is) => typeof is === "boolean") && isOptionalBool(value.not_downloaded);
}

function isGroup(value: unknown): boolean {
  if (!isTable(value) || !isText(value.key) || !isNumber(value.count)) return false;
  if (!orNull(value.before, isText) || !orNull(value.oldest, isNumber)) return false;
  if (value.rows !== undefined && !(isList(value.rows) && value.rows.every(isRow))) return false;
  return value.program === undefined || (isTable(value.program) && isNumber(value.program.count));
}

function isRoot(value: unknown): boolean {
  return isTable(value) && isText(value.harness) && orNull(value.reason, isText) && orNull(value.parts, isNumber);
}

const isShape = (data: unknown): data is Record<string, unknown> => isTable(data) && data.shape === SHAPE;
/** A local date as the server writes it, `YYYY-MM-DD`. */
const isDay = (value: unknown): value is string => isText(value) && /^\d{4}-\d{2}-\d{2}$/.test(value);

/** `/api/list`'s value, or null when it isn't one. The server declares the shape, so only
 * what the model reads before drawing is checked. */
export function parseList(data: unknown): ListAnswer | null {
  if (!isShape(data) || !isNumber(data.now) || !isDay(data.today)) return null;
  if (!isOptionalBool(data.finds_typed) || !isOptionalBool(data.typed_late)) return null;
  if (!isNumber(data.all) || !isNumber(data.total) || !orNull(data.unreadable, isNumber)) return null;
  if (!isList(data.roots) || !data.roots.every(isRoot)) return null;
  if (!isList(data.harnesses)
      || !data.harnesses.every((row) => isTable(row) && isText(row.harness) && isNumber(row.count))) return null;
  if (!isList(data.groups) || !data.groups.every(isGroup) || !orNull(data.home, isText)) return null;
  setHarnessNames(data.harness_names);
  return { ...(data as unknown as ListAnswer), home: (data.home ?? null) as string | null };
}

/** `/api/more`'s value, or null: the next rows of a group, or the next older days. */
export function parseMore(data: unknown): MoreAnswer | null {
  if (!isShape(data) || !orNull(data.before, isText) || !isOptionalBool(data.typed_late)) return null;
  if (isList(data.groups)) {
    if (!data.groups.every(isGroup) || !isNumber(data.left)) return null;
  } else if (!isText(data.group) || !orNull(data.kind, isText) || !isList(data.rows) || !data.rows.every(isRow)) {
    return null;
  }
  return data as unknown as MoreAnswer;
}

/** `/api/session`'s value, or null. */
export function parseSession(data: unknown): SessionAnswer | null {
  if (!isShape(data) || !isRow({ ...data, subagents: null }) || !orNull(data.reply, isMessage)) return null;
  if (!orNull(data.subagents, (value) => isList(value) && value.every(isTable))) return null;
  if (!orNull(data.more, isNumber)) return null;
  if (!orNull(data.resume, (value) => isTable(value) && isText(value.command) && orNull(value.folder, isText))) return null;
  if (!orNull(data.home, isText) || !isDay(data.today) || !orNull(data.prompts, isNumber)) return null;
  if (data.archive_root !== undefined && !isText(data.archive_root)) return null;
  return {
    ...(data as unknown as SessionAnswer),
    reply: (data.reply ?? null) as Message | null,
    subagents: (data.subagents ?? null) as SessionSubagent[] | null,
    more: (data.more ?? null) as number | null,
    resume: (data.resume ?? null) as SessionAnswer["resume"],
    home: (data.home ?? null) as string | null,
    prompts: (data.prompts ?? null) as number | null,
  };
}

function isOlderFolder(value: unknown): boolean {
  return isTable(value) && isText(value.root) && isText(value.harness) && isText(value.state)
    && orNull(value.reason, isText) && isNumber(value.read) && orNull(value.at, isNumber)
    && isNumber(value.unreadable) && (value.count === undefined || isNumber(value.count));
}

/** `/api/archived`'s value, or null. */
export function parseArchived(data: unknown): ArchivedAnswer | null {
  if (!isTable(data) || !isNumber(data.count) || !orNull(data.oldest, isNumber)) return null;
  if (!isList(data.rows) || !data.rows.every(isRow) || !orNull(data.before, isText)) return null;
  if (!isNumber(data.compressed) || !isTable(data.program) || !isNumber(data.program.count)) return null;
  if (!isList(data.folders) || !data.folders.every(isOlderFolder) || !isOptionalBool(data.typed_late)) return null;
  return {
    ...(data as unknown as ArchivedAnswer),
    oldest: (data.oldest ?? null) as number | null,
    before: (data.before ?? null) as string | null,
  };
}

/** `/api/folders`' value, or null. */
export function parseFolders(data: unknown): FoldersAnswer | null {
  if (!isShape(data) || !isList(data.folders) || !isNumber(data.more)) return null;
  if (!isOptionalBool(data.typed_late)) return null;
  if (!data.folders.every((row) => isTable(row) && isText(row.folder) && isNumber(row.count)
                          && orNull(row.changed, isNumber))) return null;
  if (!orNull(data.projects, (value) => isList(value) && value.every((row) => isTable(row) && isText(row.key)
                                                                       && isNumber(row.count) && orNull(row.changed, isNumber)))) {
    return null;
  }
  if (!orNull(data.projects_detail, isText)) return null;
  return {
    ...(data as unknown as FoldersAnswer),
    projects: (data.projects ?? null) as ProjectCount[] | null,
    projects_detail: (data.projects_detail ?? null) as string | null,
  };
}
