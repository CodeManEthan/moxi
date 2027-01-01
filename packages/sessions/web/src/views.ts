// What sessions' page and window block show for each state of their data, worked out with
// no DOM so the Node tests can read it. Every string here goes into the page as text.

import type { Entry, Failure, Header, Listing, Row, WindowAnswer, WindowState } from "./feed.ts";
import { displayName } from "./harness-names.ts";
import type { ApiResult, Times } from "/m/ui/client.js";

/** The harnesses whose sessions the page reads. */
export const HARNESSES = ["claude", "codex", "opencode", "muse", "grok", "antigravity", "pi", "copilot", "chat"] as const;
export type Harness = (typeof HARNESSES)[number];

/** Each harness's name as the page shows it. */
export const HARNESS_LABELS: Record<Harness, string> = {
  get chat() { return displayName("chat"); },
  get claude() { return displayName("claude"); },
  get codex() { return displayName("codex"); },
  get opencode() { return displayName("opencode"); },
  get muse() { return displayName("muse"); },
  get grok() { return displayName("grok"); },
  get antigravity() { return displayName("antigravity"); },
  get pi() { return displayName("pi"); },
  get copilot() { return displayName("copilot"); },
};

export const harnessLabel = (name: string): string => displayName(name);

/** A message's text is shown up to this many characters until it is expanded. */
export const CUT = 2000;
/** The most of a message's text the page server sends, in UTF-8 bytes. */
export const SENT_MAX = 65536;

/** A data shape the view reads from: what a `Feed` holds. */
export interface FeedState<V> {
  loading: boolean;
  gone: boolean;
  failure: Failure | null;
  refused: string | null;
  value: V | null;
}

/** One session: a harness, its own id and, for a Claude Code subagent, the agent's id. */
export interface Target {
  harness: Harness;
  session: string;
  agent: string | null;
}

export const isHarness = (value: unknown): value is Harness =>
  typeof value === "string" && (HARNESSES as readonly string[]).includes(value);

// -- routes ---------------------------------------------------------------------------------

/** What the page's route names: the list, one session, or nothing it knows. */
export type PageRoute =
  | { view: "list" }
  | { view: "session"; target: Target }
  | { view: "unknown"; line: string };

/** The line for a route the page has no view for. */
export const UNKNOWN_ROUTE = "There is no such view here. Find the session in the list by its name, id or folder.";
/** The line for a route that names an agent under a harness whose subagents are sessions
 * of their own. */
export const AGENT_OWN_SESSION = "Only a Claude Code, Muse Code or Copilot subagent opens under its "
  + "parent's session. An OpenCode, Codex or Grok Build subagent is a session of its own: open it "
  + "by its own id.";

/** The harnesses whose subagent opens under its parent's session, by its agent id. */
export const UNDER_PARENT: readonly string[] = ["claude", "muse", "copilot"];

/** Where the subagent `agent` of `session` is read, as its harness keeps it: under its
 * parent's session for a harness in `UNDER_PARENT`, else as a session of its own, by its
 * id. */
export function subagentTarget(harness: Harness, session: string, agent: string): Target {
  return UNDER_PARENT.includes(harness) ? { harness, session, agent } : { harness, session: agent, agent: null };
}

/** The route `route` (the part of the URL after `/m/sessions/`) names: `""` for the
 * list, `<harness>/<session>`, or `<harness>/<session>/<agent>` for a harness in
 * `UNDER_PARENT`. Each part is
 * percent-decoded. */
export function parseRoute(route: string): PageRoute {
  const path = route.split(/[?#]/)[0].replace(/^\/+|\/+$/g, "");
  if (path === "") return { view: "list" };
  const parts = path.split("/");
  if (parts.length < 2 || parts.length > 3 || parts.some((part) => part === "")) {
    return { view: "unknown", line: UNKNOWN_ROUTE };
  }
  let decoded: string[];
  try {
    decoded = parts.map((part) => decodeURIComponent(part));
  } catch {
    return { view: "unknown", line: UNKNOWN_ROUTE };
  }
  const [harness, session, agent] = decoded;
  if (!isHarness(harness)) return { view: "unknown", line: UNKNOWN_ROUTE };
  if (agent !== undefined && !UNDER_PARENT.includes(harness)) return { view: "unknown", line: AGENT_OWN_SESSION };
  return { view: "session", target: { harness, session, agent: agent ?? null } };
}

/** The page's route for `target`, each part percent-encoded. */
export function routeOf(target: Target): string {
  const parts = [target.harness, target.session, ...(target.agent !== null ? [target.agent] : [])];
  return parts.map((part) => encodeURIComponent(part)).join("/");
}

// -- the routes' queries --------------------------------------------------------------------

/** The query key a read of an older session carries, which lets the page server look in
 * the folders kept for older sessions, and its one value. */
export const OLDER_KEY = "archived";
export const OLDER_ASKED = "1";

/** `path` with the older sessions' key when `older`, else as it is: for the reads that
 * take no `Ask`, the session's facts (`/api/session`), its shells and its head. */
export function withOlder(path: string, older: boolean): string {
  if (!older) return path;
  return `${path}${path.includes("?") ? "&" : "?"}${new URLSearchParams({ [OLDER_KEY]: OLDER_ASKED })}`;
}

/** What a read of a session asks besides the session. */
export interface Ask {
  /** Look in archive folders too when no live folder has the session (`archived=1`). */
  archived?: boolean;
  /** Answer a transcript that can't be shown with its state (`with_state=1`). */
  withState?: boolean;
  /** The moment to read around, epoch seconds, in place of the last turns. */
  at?: number | null;
  /** The kind of record the moment is, of `MOMENT_KINDS`. */
  kind?: MomentKind | null;
  /** With `at`: how many records before and after it, `MOMENT_DEFAULT` each unless set. */
  earlier?: number;
  later?: number;
}

/** The kinds of record a moment can be: a person's or a model's message, a tool call, a
 * tool result. */
export const MOMENT_KINDS = ["user", "assistant", "tool", "result"] as const;
export type MomentKind = (typeof MOMENT_KINDS)[number];
export const isMomentKind = (value: unknown): value is MomentKind =>
  typeof value === "string" && (MOMENT_KINDS as readonly string[]).includes(value);
/** The records a moment's read takes on either side unless asked; `Show earlier` and
 * `Show later` each ask for `MOMENT_STEP` more on their side, up to `MOMENT_MAX`. */
export const MOMENT_DEFAULT = 30;
export const MOMENT_STEP = 60;
export const MOMENT_MAX = 480;
/** What a screen reader hears on the record of the moment. */
export const HERE_LINE = "The moment you opened";
/** The line on a side that reached `MOMENT_MAX` with more to come. */
export const REST_LINE = "Open in Sessions for the rest";

/** What one side of a moment's records offers: `more` (Show earlier or Show later), `rest`
 * (it reached `MOMENT_MAX`, with more to come), or null (the session has no more there). */
export type MomentSide = "more" | "rest" | null;

/** What each side of `answer`, read around a moment as `ask` asked, offers. */
export function momentSides(answer: WindowAnswer, ask: Ask): { earlier: MomentSide; later: MomentSide } {
  const side = (more: boolean, asked: number | undefined): MomentSide =>
    !more ? null : (asked ?? MOMENT_DEFAULT) >= MOMENT_MAX ? "rest" : "more";
  return { earlier: side(answer.has_earlier, ask.earlier), later: side(answer.has_later === true, ask.later) };
}

/** `ask` with `MOMENT_STEP` more records on `side`, up to `MOMENT_MAX`. */
export function askMore(ask: Ask, side: "earlier" | "later"): Ask {
  return { ...ask, [side]: Math.min(MOMENT_MAX, (ask[side] ?? MOMENT_DEFAULT) + MOMENT_STEP) };
}

/** `/api/window`'s query for `target`, with `before` for the turns before an earlier
 * answer, and what `ask` asks. */
export function windowPath(target: Target, before: string | null = null, ask: Ask = {}): string {
  const query = new URLSearchParams({ harness: target.harness, session: target.session });
  if (target.agent !== null) query.set("agent", target.agent);
  if (before !== null) query.set("before", before);
  if (typeof ask.at === "number") {
    query.set("at", String(ask.at));
    if (ask.kind !== undefined && ask.kind !== null) query.set("kind", ask.kind);
    if (ask.earlier !== undefined) query.set("earlier", String(ask.earlier));
    if (ask.later !== undefined) query.set("later", String(ask.later));
  }
  if (ask.archived === true) query.set(OLDER_KEY, OLDER_ASKED);
  if (ask.withState === true) query.set("with_state", "1");
  return `api/window?${query}`;
}

/** `/api/subagents`' query for `target`'s session, looking in archive folders too when
 * `ask` says `archived`. */
export function subagentsPath(target: Target, ask: Ask = {}): string {
  const query = new URLSearchParams({ harness: target.harness, session: target.session });
  if (ask.archived === true) query.set(OLDER_KEY, OLDER_ASKED);
  return `api/subagents?${query}`;
}

/**
 * One opening of a session on sessions' page, and whether its reads carry the older
 * sessions' key.
 *
 * A read is asked as always, with the `Ask` the view holds. When the page server refuses it (a 422: no folder it reads
 * for the list has the session), it is asked once more with the key, once per opening:
 * the opening itself and each press on `Refresh` (`again`), never a later read on a
 * timer. The ask once more is the same `Ask` with `archived` set. When that one answers,
 * the session is an older one: every later read carries `archived`, and `found` is called
 * so that the view sets it in its own `Ask` and the reads made without it are made again. When it
 * is refused too, its own sentence stands, also for the later reads refused without the
 * key; any other answer (an older server's 400, which knows no such key) keeps the first
 * refusal. `kept` starts an opening that already knows the session is an older one.
 */
export class OlderAsk {
  #older: boolean;
  #again: boolean;
  #refused: ApiResult | null = null;
  #found: () => void;

  constructor(found: () => void = () => {}, { kept = false }: { kept?: boolean } = {}) {
    this.#older = kept;
    this.#again = !kept;
    this.#found = found;
  }

  /** Whether the reads carry the key. */
  get older(): boolean {
    return this.#older;
  }

  /** Whether the ask with the key was refused in the page server's own words: no live
   * folder has the session, and a folder kept for older sessions was asked. */
  get refused(): boolean {
    return this.#refused !== null;
  }

  /** A press on `Refresh`: the next refused read asks once more with the key. */
  again(): void {
    if (!this.#older) this.#again = true;
  }

  /** One read of `ask` through `send`, with `archived` set in it once the session is an
   * older one, or for the ask once more. */
  async read(ask: Ask, send: (ask: Ask) => Promise<ApiResult>): Promise<ApiResult> {
    const keyed: Ask = { ...ask, archived: true };
    if (this.#older) return send(keyed);
    const first = await send(ask);
    if (first.status !== 422) {
      if (first.status === 200) this.#refused = null;
      return first;
    }
    if (!this.#again) return this.#refused ?? first;
    this.#again = false;
    const second = await send(keyed);
    if (second.status === 200) {
      this.#older = true;
      this.#refused = null;
      this.#found();
      return second;
    }
    if (second.status === 422) {
      this.#refused = second;
      return second;
    }
    return first;
  }
}

/** The sessions page's route that opens what `answer` shows of `target`: with
 * `?archived=1` when the answer came from an archive folder. */
export function openRoute(target: Target, answer: WindowAnswer | null): string {
  const route = routeOf(target);
  return typeof answer?.archive_root === "string" && answer.archive_root !== "" ? `${route}?archived=1` : route;
}

// -- numbers and times ----------------------------------------------------------------------

/** A count with thousands separators: `1,234,567`. */
export function fmtCount(n: number): string {
  return Math.round(n).toString().replace(/\B(?=(\d{3})+(?!\d))/g, ",");
}

/** A size in bytes: `512 B`, `1.2 KB`, `3.4 MB`. */
export function fmtBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / (1024 * 1024)).toFixed(1)} MB`;
}

/** A duration in milliseconds: `850 ms`, `1.2 s`, `3 min 4 s`. */
export function fmtDuration(ms: number): string {
  if (ms < 1000) return `${ms} ms`;
  if (ms < 60_000) return `${(ms / 1000).toFixed(1)} s`;
  const s = Math.round(ms / 1000);
  return `${Math.floor(s / 60)} min ${s % 60} s`;
}

/** What a field the page server sent as null shows: it was hidden where it came from. */
export const HIDDEN = "(hidden)";

// -- the header -----------------------------------------------------------------------------

/** One line of the header: its label and its value as text. */
export interface Field {
  name: string;
  label: string;
  value: string;
  /** Shown as code: an id or a path. */
  code: boolean;
}

/** The header's lines for an answer: harness, id, agent, title, directory, last activity,
 * version, parent, entrypoint and the file read. A value the harness did not say is left
 * out. */
export function headerFields(answer: WindowAnswer, times: Times): Field[] {
  const header: Header = answer.header;
  const fields: Field[] = [
    { name: "harness", label: "Harness", value: isHarness(answer.harness) ? HARNESS_LABELS[answer.harness] : answer.harness, code: false },
    { name: "session", label: "Session", value: answer.session, code: true },
  ];
  if (answer.agent !== null) fields.push({ name: "agent", label: "Subagent", value: answer.agent, code: true });
  const text = (name: keyof Header, label: string, code: boolean): void => {
    if (!(name in header)) return;
    const value = header[name];
    fields.push({ name, label, value: typeof value === "string" ? value : HIDDEN, code });
  };
  text("title", "Title", false);
  text("cwd", "Directory", true);
  fields.push({ name: "last_activity", label: "Last activity",
                value: answer.last_activity !== null ? times.moment(answer.last_activity, { showSeconds: true }) : "none in these turns", code: false });
  text("version", "Version", false);
  text("parent", "Parent session", true);
  text("entrypoint", "Entrypoint", false);
  fields.push({ name: "path", label: "Read from", value: answer.path ?? HIDDEN, code: true });
  return fields;
}

/** The session `target` is a subagent or child of, as its header names it: the parent
 * session itself for a Claude Code subagent, else the header's `parent`; null where the
 * header names none or names it as hidden. */
export function parentOf(answer: WindowAnswer, target: Target): Target | null {
  if (target.agent !== null) return { ...target, agent: null };
  const parent = answer.header.parent;
  return typeof parent === "string" && parent !== "" ? { harness: target.harness, session: parent, agent: null } : null;
}

/** The view's heading: the session's title, else its harness and id. */
export function headingOf(answer: WindowAnswer | null, target: Target): string {
  const title = answer?.header.title;
  if (typeof title === "string" && title !== "" && target.agent === null) return title;
  const who = `${HARNESS_LABELS[target.harness]} session ${target.session}`;
  return target.agent !== null ? `Subagent ${target.agent} of ${who}` : who;
}

// -- a message's text -----------------------------------------------------------------------

/** `text` cut to its first `n` characters, a character being a code point, so no
 * surrogate pair is split. */
export function cutAt(text: string, n: number): string {
  let count = 0;
  let index = 0;
  while (index < text.length && count < n) {
    const code = text.codePointAt(index) as number;
    index += code > 0xffff ? 2 : 1;
    count += 1;
  }
  return text.slice(0, index);
}

/** How many characters (code points) `text` holds. */
export function charCount(text: string): number {
  let count = 0;
  for (const _ of text) count += 1;
  return count;
}

/** A message's text as it is drawn. */
export interface TextView {
  /** The text shown now; null when the text was hidden. */
  shown: string | null;
  /** The text is longer than the cut, so it can be expanded or cut again. */
  long: boolean;
  /** Characters not shown now. */
  rest: number;
  /** When the page server cut the text, the line saying so. */
  sentLine: string | null;
}

/** The line for a text the page server cut. */
export function sentLine(textBytes: number): string {
  return `The page server sent only the first 64 KiB of this message's ${fmtCount(textBytes)} bytes.`;
}

/** `row`'s text, cut at `CUT` characters unless `expanded`, which shows all that was
 * sent. */
export function textView(row: Row, expanded: boolean): TextView {
  const sent = row.truncated === true && typeof row.text_bytes === "number" ? sentLine(row.text_bytes) : null;
  if (typeof row.text !== "string") return { shown: null, long: false, rest: 0, sentLine: sent };
  const total = charCount(row.text);
  const long = total > CUT;
  const shown = long && !expanded ? cutAt(row.text, CUT) : row.text;
  return { shown, long, rest: long && !expanded ? total - CUT : 0, sentLine: sent };
}

// -- records --------------------------------------------------------------------------------

/** One record as the view draws it. `key` is stable for the record within a session.
 * `word` is what a record that says something went wrong is called (`failureWord`), drawn
 * in the heavier weight before the record's own line; null for any other record. */
export type Item =
  | { type: "message"; key: string; role: string; label: string; reasoning: boolean; tags: string[]; row: Row;
      word: string | null; unknown: string[] }
  | { type: "call"; key: string; name: string; line: string; unknown: string[] }
  | { type: "result"; key: string; line: string; error: boolean; word: string | null; unknown: string[] }
  | { type: "rule"; key: string; marker: string; line: string; word: string | null; unknown: string[] }
  | { type: "request"; key: string; line: string; unknown: string[] }
  | { type: "note"; key: string; line: string; unknown: string[] };

/** A record's key: where it was read. */
export function rowKey(row: Row): string {
  const at = row.at;
  if (at.table !== undefined || at.id !== undefined) return `${at.table ?? ""}:${at.id ?? ""}:${row.kind}:${row.raw_kind}`;
  return `${at.offset ?? ""}:${at.line ?? ""}:${row.kind}:${row.raw_kind}`;
}

const ROLE_LABELS: Record<string, string> = {
  user: "User",
  assistant: "Assistant",
  system: "System",
  developer: "Developer",
};

/** The line a request row shows: its model and token counts, as the harness wrote them. */
export function requestLine(row: Row): string {
  const parts: string[] = [row.model ?? row.response_model ?? "an unnamed model"];
  const add = (value: number | null | undefined, label: string): void => {
    if (typeof value === "number") parts.push(`${fmtCount(value)} ${label}`);
  };
  add(row.input_tokens, "in");
  add(row.cache_read_input_tokens, "cache read");
  add(row.cache_creation_input_tokens, "cache write");
  add(row.output_tokens, "out");
  add(row.reasoning_output_tokens, "reasoning");
  if (typeof row.cost_usd === "number") parts.push(`$${row.cost_usd.toFixed(4)}`);
  if (row.synthetic === true) parts.push("synthetic");
  return parts.join(" · ");
}

/** The label a marker's rule carries. */
export function markerLine(row: Row): string {
  switch (row.marker) {
    case "compaction": {
      const how = [row.trigger, typeof row.pre_tokens === "number" ? `${fmtCount(row.pre_tokens)} tokens before` : null]
        .filter((part): part is string => typeof part === "string");
      return how.length ? `Compacted (${how.join(", ")})` : "Compacted";
    }
    case "turn_start": return "Turn started";
    case "turn_end": return typeof row.duration_ms === "number" ? `Turn ended after ${fmtDuration(row.duration_ms)}` : "Turn ended";
    case "turn_aborted": return "Turn aborted";
    case "rollback": return "Rolled back";
    case "settings": {
      const what = [row.model ? `model ${row.model}` : null, row.provider ? `provider ${row.provider}` : null,
                    row.service_tier ? `tier ${row.service_tier}` : null]
        .filter((part): part is string => part !== null);
      return what.length ? `Settings: ${what.join(", ")}` : "Settings";
    }
    case "title": {
      const title = typeof row.title === "string" ? row.title : HIDDEN;
      return row.title_source ? `Title (${row.title_source}): ${title}` : `Title: ${title}`;
    }
    case "session_meta": return "Session started";
    default: return `Marker ${row.marker ?? row.raw_kind}`;
  }
}

/** The line a limits row shows: each window's use. */
export function limitsLine(row: Row): string {
  const name = row.limit_name ?? row.limit_id ?? "limits";
  const windows = (row.windows ?? []).map((w) =>
    `${w.name} ${typeof w.used_percent === "number" ? `${w.used_percent}%` : "unknown"}`);
  return windows.length ? `Limits (${name}): ${windows.join(", ")}` : `Limits (${name})`;
}

/** The word for a tool result its harness marked as failed. */
export const FAILED = "Failed";
/** The word for a message its harness wrote in place of a reply that failed. */
export const ERROR = "Error";
/** The mark Claude Code puts on the message it writes when a request fails. */
export const ERROR_FLAG = "isApiErrorMessage";

/** The word a record that says something went wrong is called, or null: `Failed` for a
 * tool result marked as an error, `Error` for a message carrying its harness's error
 * mark. A failure is said in this word and in no colour, so it is in the page's text. A
 * tool call says nothing of how it ended (its result does), so it has no word. */
export function failureWord(row: Row): string | null {
  if (row.kind === "tool_result") return row.is_error === true ? FAILED : null;
  if (row.kind === "message") return (row.flags ?? []).includes(ERROR_FLAG) ? ERROR : null;
  return null;
}

/** What one record draws as. A message is text; a synthetic message is a labelled rule; a
 * tool call is its one-line summary; a tool result is its size and error flag; a marker is
 * a labelled rule; a request is its model and token counts. */
export function itemOf(row: Row): Item {
  const key = rowKey(row);
  const unknown = row.unknown;
  const word = failureWord(row);
  switch (row.kind) {
    case "message": {
      if (row.synthetic === true) {
        const text = typeof row.text === "string" ? cutAt(row.text.split("\n")[0], 200) : HIDDEN;
        return { type: "rule", key, marker: "synthetic", line: `Synthetic: ${text}`, word, unknown };
      }
      const role = row.role ?? "unknown";
      const reasoning = row.reasoning === true;
      const label = reasoning ? "Thinking" : (ROLE_LABELS[role] ?? (row.role ? row.role : "Message"));
      const tags = [...(row.flags ?? [])];
      if (typeof row.model === "string") tags.push(row.model);
      return { type: "message", key, role, label, reasoning, tags, row, word, unknown };
    }
    case "tool_call": {
      const name = row.name ?? "tool";
      const line = typeof row.summary === "string" ? row.summary : HIDDEN;
      return { type: "call", key, name, line, unknown };
    }
    case "tool_result": {
      const size = typeof row.size_bytes === "number" ? fmtBytes(row.size_bytes) : "size unknown";
      const error = row.is_error === true;
      return { type: "result", key, line: error ? `Result: error, ${size}` : `Result: ${size}`, error, word, unknown };
    }
    case "marker":
      return { type: "rule", key, marker: row.marker ?? row.raw_kind, line: markerLine(row), word, unknown };
    case "request":
      return { type: "request", key, line: requestLine(row), unknown };
    case "limits":
      return { type: "note", key, line: limitsLine(row), unknown };
    case "malformed":
      return { type: "note", key, line: `A line that can't be read (${row.why ?? "malformed"}${row.unterminated ? ", unterminated" : ""})`, unknown };
    default:
      return { type: "note", key, line: `${row.recognised === false ? "Unrecognised record" : "Record"} ${row.raw_kind}`, unknown };
  }
}

/** The line naming what a record's harness did not say. */
export function unknownLine(unknown: string[]): string | null {
  return unknown.length ? `Not said: ${unknown.join(", ")}` : null;
}

// -- the window, with the pages read before it ----------------------------------------------

/** The window as it is drawn. */
export interface WindowView {
  /** `loading`, `up`, `refused` (the page server said why it can't read this session),
   * `missing`, `offline` or `unreadable` (asked with its state, the page server said why
   * the transcript can't be shown), `failed` (the read failed; the last window read is
   * kept), or `gone` (sessions went away; nothing is drawn). */
  state: "loading" | "up" | "refused" | "missing" | "offline" | "unreadable" | "failed" | "gone";
  answer: WindowAnswer | null;
  line: string | null;
}

export function windowView(data: FeedState<WindowAnswer>): WindowView {
  if (data.gone) return { state: "gone", answer: null, line: null };
  if (data.refused !== null) return { state: "refused", answer: null, line: data.refused };
  const said = data.value?.state;
  if (data.failure === null && said !== undefined && said !== "shown") {
    return { state: said, answer: null, line: data.value?.line ?? null };
  }
  if (data.failure !== null) {
    return { state: "failed", answer: said !== undefined && said !== "shown" ? null : data.value, line: data.failure.why };
  }
  if (data.loading || data.value === null) return { state: "loading", answer: null, line: null };
  return { state: "up", answer: data.value, line: null };
}

/** What the window block tells its page of the transcript: its state, and sessions' line
 * for all but `shown`. */
export interface StateSaid {
  state: WindowState;
  line: string | null;
}

/** The state the block tells its page, or null while there is none to tell (the first
 * read, or sessions gone). A refusal is `unreadable` with its reason, and so is a failed
 * read with no window read before it; a failed read keeps the state of the window kept. */
export function stateSaid(data: FeedState<WindowAnswer>): StateSaid | null {
  if (data.gone) return null;
  if (data.refused !== null) return { state: "unreadable", line: data.refused };
  const value = data.value;
  if (value === null) {
    return data.failure !== null ? { state: "unreadable", line: data.failure.why } : null;
  }
  const state = value.state ?? "shown";
  return { state, line: state === "shown" ? null : value.line ?? null };
}

/** The records of the newest window and the earlier pages read before it (oldest page
 * first), oldest record first, and where "Earlier" reads from next. */
export interface Pages {
  items: Item[];
  hasEarlier: boolean;
  before: string | null;
  /** The line for a backward read that stopped at its byte limit, else null. */
  limitLine: string | null;
  /** The line for a window that reaches the session's first record, else null. */
  startLine: string | null;
  /** The place in `items` of the record of the moment a read around one names; null for
   * any other read. */
  here: number | null;
}

export const LIMIT_LINE = "The read stopped at its size limit, so the oldest turn shown may be cut short.";
export const START_LINE = "This is the start of the session.";

export function pages(latest: WindowAnswer, earlier: WindowAnswer[]): Pages {
  const oldest = earlier[0] ?? latest;
  const rows = [...earlier, latest].flatMap((answer) => answer.records);
  // One line can hold several records of one kind (two text blocks of one assistant
  // line): the second and later of a key are told apart by their count.
  const seen = new Map<string, number>();
  const items = rows.map((row) => {
    const item = itemOf(row);
    const n = seen.get(item.key) ?? 0;
    seen.set(item.key, n + 1);
    return n === 0 ? item : { ...item, key: `${item.key}#${n}` };
  });
  return {
    items,
    hasEarlier: oldest.has_earlier && oldest.before !== null,
    before: oldest.has_earlier ? oldest.before : null,
    limitLine: oldest.ended === "limit" ? LIMIT_LINE : null,
    startLine: !oldest.has_earlier ? START_LINE : null,
    here: earlier.length === 0 && typeof latest.here === "number" && latest.here < items.length ? latest.here : null,
  };
}

/** Whether the earlier pages read before a refresh still sit right before the newly read
 * window: the same session, and a window that starts where the last one started. When it
 * starts elsewhere (a new turn pushed the oldest one out), they are dropped. */
export function keepEarlier(last: WindowAnswer | null, next: WindowAnswer): boolean {
  return last !== null && last.harness === next.harness && last.session === next.session
    && last.agent === next.agent && last.before === next.before;
}

// -- subagents ------------------------------------------------------------------------------

/** One subagent as the listing draws it. */
export interface EntryView {
  agentId: string;
  /** Its type, else "subagent". */
  type: string;
  /** Its description; null when it has none, `HIDDEN` when it was hidden. */
  description: string | null;
  route: string;
  /** What the window block opens it with. */
  target: Target | null;
  size: string | null;
}

/** The listing as it is drawn. */
export interface ListingView {
  /** The listing's own state, or `loading`, `refused`, `failed` or `gone` as for the
   * window. */
  state: "loading" | "listed" | "none" | "unreadable" | "unsupported" | "refused" | "failed" | "gone";
  entries: EntryView[];
  /** The line to show: the reason for `unreadable`, `unsupported`, `refused` and
   * `failed`, the line for `none`. */
  line: string | null;
  /** Each part that could not be read, as `where: reason`. */
  parts: string[];
}

export const NO_SUBAGENTS = "This session has no subagents.";

export function entryView(entry: Entry, harness: string): EntryView {
  const description = "description" in entry
    ? (typeof entry.description === "string" ? entry.description : HIDDEN) : null;
  return {
    agentId: entry.agent_id,
    type: typeof entry.agent_type === "string" && entry.agent_type !== "" ? entry.agent_type : "subagent",
    description,
    route: entry.route,
    target: isHarness(harness) ? { harness, session: entry.session, agent: entry.agent ?? null } : null,
    size: typeof entry.size === "number" ? fmtBytes(entry.size) : null,
  };
}

export function listingView(data: FeedState<Listing>): ListingView {
  const base = { entries: [] as EntryView[], line: null, parts: [] as string[] };
  if (data.gone) return { ...base, state: "gone" };
  if (data.refused !== null) return { ...base, state: "refused", line: data.refused };
  const listing = data.value;
  const kept = listing !== null ? listing.entries.map((entry) => entryView(entry, listing.harness)) : [];
  if (data.failure !== null) return { ...base, state: "failed", entries: kept, line: data.failure.why };
  if (data.loading || listing === null) return { ...base, state: "loading" };
  const parts = listing.unreadable_parts.map((part) =>
    `${part.where ?? HIDDEN}: ${part.reason ?? HIDDEN}`);
  const reason = listing.state === "unreadable" || listing.state === "unsupported"
    ? (listing.reason ?? HIDDEN) : listing.state === "none" ? NO_SUBAGENTS : null;
  return { state: listing.state, entries: kept, line: reason, parts };
}
