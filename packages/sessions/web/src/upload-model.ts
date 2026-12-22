// The Upload panel's model (`upload.ts`): the words the panel shows and what it makes of
// `/api/uploads/formats` and `/api/uploads/runs`. It makes no request and touches no page.
//
// A run's files are shown by their position `n`, from 1. The panel holds the names it sent
// and passes them in; a run it didn't send (a page reloaded during a run) has none, and
// each of its files is `file 3`. The record the routes read keeps no name.

export const UPLOAD = "Upload";
export const CLOSE = "Close";
export const DROP_HERE = "Drop session files or a folder here";
export const PICK_FILES = "Choose files";
export const PICK_FOLDER = "Choose a folder";
export const FORMATS = "Formats";
/** What the file picker offers; a folder dropped or picked sends every file in it. */
export const ACCEPT = ".zip,.json,.jsonl";
/** How often the panel reads `/api/uploads/runs` while a run is unfinished. */
export const POLL_MS = 2000;
export const NOTHING_SENT = "No file could be sent, so nothing was read.";
export const OPEN_FAILED = "The upload couldn't be started";

const UNFINISHED = new Set(["open", "queued", "running"]);
const STATE_WORDS: Record<string, string> = {
  open: "Sending", queued: "Waiting to start", running: "Reading", done: "Done", failed: "Failed",
};
const COUNT_KEYS = ["added", "updated", "unchanged", "kept", "here"] as const;

export type Counts = Record<(typeof COUNT_KEYS)[number] | "skipped" | "refused", number>;

export interface RunFile {
  n: number;
  formats: string[];
  counts: Counts;
  members: number;
  skipped: number;
  refused: number;
  reasons: string[];
}

export interface Run {
  run: string;
  state: string;
  opened: number | null;
  at: number | null;
  why: string | null;
  counts: Counts | null;
  files: RunFile[];
}

export interface Format {
  name: string;
  line: string;
}

export interface Formats {
  formats: Format[];
  maxFileBytes: number;
}

/** One file as the panel sends it: where the upload got to, or why it was not sent. */
export interface Sent {
  sent: number;
  total: number;
  refused: string | null;
}

export interface FileLine {
  n: number;
  name: string;
  detail: string;
}

const isObject = (value: unknown): value is Record<string, any> =>
  typeof value === "object" && value !== null && !Array.isArray(value);
const isNumber = (value: unknown): value is number => typeof value === "number" && Number.isFinite(value);
const isWords = (value: unknown): value is string[] =>
  Array.isArray(value) && value.every((item) => typeof item === "string");

/** `/api/uploads/formats` of shape 1, or null for anything else. */
export function parseFormats(data: unknown): Formats | null {
  if (!isObject(data) || data.shape !== 1 || !Array.isArray(data.formats) || !isNumber(data.max_file_bytes)) return null;
  if (!data.formats.every((f: unknown) => isObject(f) && typeof f.name === "string" && typeof f.line === "string")) {
    return null;
  }
  return { formats: data.formats.map((f: Format) => ({ name: f.name, line: f.line })), maxFileBytes: data.max_file_bytes };
}

function parseCounts(value: unknown): Counts | null {
  if (!isObject(value)) return null;
  const keys = [...COUNT_KEYS, "skipped", "refused"];
  return keys.every((key) => isNumber(value[key])) ? Object.fromEntries(keys.map((key) => [key, value[key]])) as Counts
    : null;
}

function parseFile(value: unknown): RunFile | null {
  if (!isObject(value) || !isNumber(value.n) || !isWords(value.formats) || !isWords(value.reasons)) return null;
  const counts = parseCounts(value.counts);
  if (counts === null || !isNumber(value.members) || !isNumber(value.skipped) || !isNumber(value.refused)) return null;
  return { n: value.n, formats: value.formats, counts, members: value.members, skipped: value.skipped,
           refused: value.refused, reasons: value.reasons };
}

/** `/api/uploads/runs` of shape 1, oldest first, or null for anything else. */
export function parseRuns(data: unknown): Run[] | null {
  if (!isObject(data) || data.shape !== 1 || !Array.isArray(data.runs)) return null;
  const runs: Run[] = [];
  for (const item of data.runs) {
    if (!isObject(item) || typeof item.run !== "string" || typeof item.state !== "string" || !Array.isArray(item.files)) {
      return null;
    }
    const counts = item.counts === null ? null : parseCounts(item.counts);
    const files = item.files.map(parseFile);
    if ((item.counts !== null && counts === null) || files.some((file) => file === null)) return null;
    runs.push({ run: item.run, state: item.state, opened: isNumber(item.opened) ? item.opened : null,
                at: isNumber(item.at) ? item.at : null, why: typeof item.why === "string" ? item.why : null,
                counts, files: files as RunFile[] });
  }
  return runs;
}

/** A file's name in the set: its path in the folder dropped or picked, else its name. */
export function nameOf(file: { name: string; webkitRelativePath?: string }, path?: string): string {
  const inFolder = path ?? file.webkitRelativePath ?? "";
  return inFolder.replace(/^\/+/, "") || file.name;
}

/** Whether a run in this state may still change, so the panel keeps reading. */
export function unfinished(state: string | null | undefined): boolean {
  return state != null && UNFINISHED.has(state);
}

/** The run the panel shows: its own, else the newest unfinished run the record keeps. */
export function shownRun(runs: Run[], own: string | null): Run | null {
  if (own !== null) return runs.find((run) => run.run === own) ?? null;
  return [...runs].reverse().find((run) => unfinished(run.state)) ?? null;
}

export function stateWord(state: string): string {
  return STATE_WORDS[state] ?? state;
}

/** A size in bytes in words: `512 B`, `12 KB`, `3.4 MB`. */
export function sizeWords(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  const mib = bytes / (1024 * 1024);
  return `${mib < 10 ? mib.toFixed(1) : Math.round(mib)} MB`;
}

/** `1 added, 2 unchanged`, the counts that aren't 0; empty when all are. */
export function countWords(counts: Counts): string {
  return COUNT_KEYS.filter((key) => counts[key] > 0).map((key) => `${counts[key]} ${key}`).join(", ");
}

function outcome(file: RunFile): string {
  const parts = [];
  const counts = countWords(file.counts);
  if (counts !== "") parts.push(counts);
  if (file.skipped) parts.push(`${file.skipped} skipped`);
  if (file.refused) parts.push(`${file.refused} refused`);
  const said = parts.length ? parts.join(", ") : file.members ? "read" : "nothing read";
  return file.reasons.length ? `${said}: ${file.reasons.join("; ")}` : said;
}

/** The run's line: its state, and when it is done its counts, or why it failed. */
export function runLine(run: Run): string {
  const word = stateWord(run.state);
  if (run.state === "failed") return run.why ? `${word}: ${run.why}` : word;
  if (run.state === "done" && run.counts !== null) {
    const counts = countWords(run.counts);
    return counts !== "" ? `${word}: ${counts}` : `${word}: no session read`;
  }
  return word;
}

/**
 * Each file's line by its position: its name where the panel holds the names it sent, else
 * `file 3`; then what the run says of it once it is read, else how much of it was sent.
 */
export function fileLines(names: string[] | null, sent: Sent[] | null, run: Run | null): FileLine[] {
  const count = Math.max(names?.length ?? 0, run?.files.length ?? 0);
  const lines: FileLine[] = [];
  for (let n = 1; n <= count; n++) {
    const name = names?.[n - 1] ?? `file ${n}`;
    const going = sent?.[n - 1];
    const read = run !== null && run.state === "done" ? run.files.find((file) => file.n === n) : undefined;
    let detail = "";
    if (going?.refused != null) detail = `not sent: ${going.refused}`;
    else if (read !== undefined) detail = outcome(read);
    else if (going !== undefined) {
      detail = going.sent >= going.total ? `${sizeWords(going.total)} sent`
        : `${sizeWords(going.sent)} of ${sizeWords(going.total)}`;
    }
    lines.push({ n, name, detail });
  }
  return lines;
}
