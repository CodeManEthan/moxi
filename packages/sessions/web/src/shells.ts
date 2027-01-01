// A session's background shells, worked out with no DOM, no Lit and no request so the Node
// tests can read them.
//
// sessions' `/api/shells` gives every Claude Code and Codex shell the session and its
// subagents (or spawned threads) ran: its start, its end, how it exited and the last of its
// output. A shell with no end recorded is `open`, which is not running: it reads running
// only while turns lists the session, and where the session offers `shells` (Codex) only
// while turns' whole agent list for the session names the shell. turns' own `/api/shells`
// gives such a running shell's live tail, which the pane shows in place of sessions' when
// it was written later.
//
// A shell's output comes as its program wrote it; `shownTail` strips the terminal's escapes
// and control characters before the page draws it. Every string here goes into the page
// as text.

import { firstLine } from "./activity.ts";
import type { LiveSession } from "./live.ts";
import { withOlder } from "./views.ts";

/** How a shell ended, or `open` while no end is recorded. */
export type ShellStatus = "open" | "completed" | "failed" | "stopped" | "ended";

const STATUSES: readonly string[] = ["open", "completed", "failed", "stopped", "ended"];

/** One shell, as sessions' `/api/shells` sends it. */
export interface Shell {
  id: string;
  /** The subagent whose loop started it; null for the session's own. */
  agent: string | null;
  command: string | null;
  description: string | null;
  cwd: string | null;
  started_at: number | null;
  noted_at: number | null;
  status: ShellStatus;
  ended_at: number | null;
  exit_code: number | null;
  tail: string | null;
  tail_cut: boolean;
  tail_at: number | null;
}

/** What sessions said of a session's shells: newest noted first, and whether it read all. */
export interface Shells {
  entries: Shell[];
  complete: boolean;
}

/** A running Codex shell's live tail, as turns' `/api/shells` sends it. */
export interface LiveTail {
  id: string;
  tail: string | null;
  tail_cut: boolean;
  tail_at: number | null;
}

const isRow = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);
const finite = (value: unknown): number | null =>
  (typeof value === "number" && Number.isFinite(value) ? value : null);
const text = (value: unknown): string | null => (typeof value === "string" ? value : null);

/** The read of `session`'s shells, relative to sessions' page or to turns' page alike;
 * with the older sessions' key when `older`, which only sessions' page sends. */
export function shellsPath(harness: string, session: string, older = false): string {
  return withOlder(`api/shells?${new URLSearchParams({ harness, session })}`, older);
}

/** The line for an older session whose shells could not all be read: part of its files is
 * not on this disk, or the read was refused. It never reads as a session with none. */
export const SHELLS_UNREAD = "Moxi couldn't read all of this session's background shells.";

/** Whether the read of an older session's shells, `status` and the parsed `shells`, left
 * some of them unread: a refusal, an answer that could not be read, or `complete` false. */
export function shellsUnread(status: number, shells: Shells | null): boolean {
  return status !== 200 || shells === null || !shells.complete;
}

/** Whether turns reads `live`'s running shells, their ids in its agent list and their
 * tails from its `/api/shells`: the session offers `shells`. */
export function tailsLive(live: LiveSession | null): boolean {
  return live !== null && live.capabilities.includes("shells");
}

/** The harnesses whose sessions have shells to read. */
export const SHELL_HARNESSES: readonly string[] = ["claude", "codex"];

function parseShell(item: unknown): Shell | null {
  if (!isRow(item) || typeof item.id !== "string" || typeof item.status !== "string"
      || !STATUSES.includes(item.status)) return null;
  const exit = finite(item.exit_code);
  return {
    id: item.id,
    agent: text(item.agent),
    command: text(item.command),
    description: text(item.description),
    cwd: text(item.cwd),
    started_at: finite(item.started_at),
    noted_at: finite(item.noted_at),
    status: item.status as ShellStatus,
    ended_at: finite(item.ended_at),
    exit_code: exit !== null && Number.isInteger(exit) ? exit : null,
    tail: text(item.tail),
    tail_cut: item.tail_cut === true,
    tail_at: finite(item.tail_at),
  };
}

/** sessions' answer; null for one that isn't one. An entry that can't be read is left out
 * and the answer read as not whole. */
export function parseShells(data: unknown): Shells | null {
  if (!isRow(data) || !Array.isArray(data.entries)) return null;
  const entries = data.entries.map(parseShell).filter((one): one is Shell => one !== null);
  return { entries, complete: data.complete === true && entries.length === data.entries.length };
}

/** turns' answer, by shell id; null for one that isn't one. */
export function parseLiveTails(data: unknown): Map<string, LiveTail> | null {
  if (!isRow(data) || !Array.isArray(data.entries)) return null;
  const tails = new Map<string, LiveTail>();
  for (const item of data.entries) {
    if (!isRow(item) || typeof item.id !== "string") continue;
    tails.set(item.id, { id: item.id, tail: text(item.tail), tail_cut: item.tail_cut === true, tail_at: finite(item.tail_at) });
  }
  return tails;
}

/** What names one shell on the page: a harness can give an id again, so its start too. */
export function shellKey(shell: Shell): string {
  return `${shell.agent ?? ""}:${shell.id}:${shell.noted_at ?? ""}`;
}

/**
 * The keys of the open shells that read running. With no turns session for it (`live`
 * null: turns isn't installed, isn't read, or doesn't list the session) none does. Where
 * the session offers `shells` (Codex, whose agent list names its shells), an open shell
 * runs only while turns' agent list for the session was read whole and names its id as a
 * shell; elsewhere, where the agent list names no shells, every open shell of a session
 * turns lists runs.
 */
export function runningKeys(shells: readonly Shell[], live: LiveSession | null): Set<string> {
  const running = new Set<string>();
  if (live === null) return running;
  let named: Set<string> | null = null;
  if (tailsLive(live)) {
    if (live.agents === null || !live.agents.complete) return running;
    named = new Set(live.agents.entries.filter((agent) => agent.kind === "shell").map((agent) => agent.id));
  }
  for (const shell of shells) {
    if (shell.status === "open" && (named === null || named.has(shell.id))) running.add(shellKey(shell));
  }
  return running;
}

/** What a shell is in a few words: its description, else its command's first line; null
 * where neither is known. */
export function shellWhat(shell: Shell): string | null {
  if (shell.description !== null && shell.description.trim() !== "") return firstLine(shell.description);
  const line = firstLine(shell.command);
  return line !== "" ? line : null;
}

/** A span of seconds as the thread says it: `12s`, `3m 12s`, `2h 5m`. */
export function ranWords(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  if (s < 60) return `${s}s`;
  if (s < 3600) return `${Math.floor(s / 60)}m ${s % 60}s`;
  return `${Math.floor(s / 3600)}h ${Math.floor((s % 3600) / 60)}m`;
}

const END_WORDS: Record<Exclude<ShellStatus, "open">, string> = {
  completed: "Shell finished",
  failed: "Shell failed",
  stopped: "Shell stopped",
  ended: "Shell ended",
};

/** A shell's start item: `Shell started · Run the tests`, or `Shell started` where neither
 * its description nor its command is known. */
export function shellStartWords(shell: Shell): string {
  const what = shellWhat(shell);
  return what !== null ? `Shell started · ${what}` : "Shell started";
}

/** A shell's end item: `Shell finished · exit 0 · ran 3m 12s`, `Shell failed · exit 1 ·
 * ran 4s`, `Shell stopped`, `Shell ended`; the exit where it is known, and how long it ran
 * where it finished or failed and both its times are known. */
export function shellEndWords(shell: Shell): string {
  if (shell.status === "open") return shellStartWords(shell);
  const parts = [END_WORDS[shell.status]];
  if (shell.exit_code !== null) parts.push(`exit ${shell.exit_code}`);
  if ((shell.status === "completed" || shell.status === "failed") && shell.started_at !== null && shell.ended_at !== null) {
    parts.push(`ran ${ranWords(shell.ended_at - shell.started_at)}`);
  }
  return parts.join(" · ");
}

/** A shell's one line: `Shell · Run the tests · exit 0`. On its end item it says how it
 * ended (its exit, else `stopped` or `ended`); on a start with no end, only what it is. */
export function shellMiniWords(shell: Shell, ended: boolean): string {
  const parts = ["Shell"];
  const what = shellWhat(shell);
  if (what !== null) parts.push(what);
  if (ended && shell.status !== "open") {
    if (shell.exit_code !== null) parts.push(`exit ${shell.exit_code}`);
    else if (shell.status !== "completed") parts.push(shell.status);
  }
  return parts.join(" · ");
}

/** The word for a shell's state in its pane: `running`, or how it ended; null for an open
 * shell that doesn't read running, of which nothing is known. */
export function shellStateWords(shell: Shell, running: boolean): string | null {
  if (running) return "running";
  switch (shell.status) {
    case "completed": return "finished";
    case "open": return null;
    default: return shell.status;
  }
}

/** The tail the pane shows: turns' live one in place of sessions' for a running shell
 * where it was written later; else sessions'. `live` true for turns' own. */
export function paneTail(shell: Shell, liveTail: LiveTail | null, running: boolean):
    { tail: string | null; cut: boolean; at: number | null; live: boolean } {
  if (running && liveTail !== null && liveTail.tail !== null && liveTail.tail_at !== null
      && (shell.tail_at === null || liveTail.tail_at > shell.tail_at)) {
    return { tail: liveTail.tail, cut: liveTail.tail_cut, at: liveTail.tail_at, live: true };
  }
  return { tail: shell.tail, cut: shell.tail_cut, at: shell.tail_at, live: false };
}

/** `last 4 KB`, beside a tail that is not the whole output. */
export const LAST_4_KB = "last 4 KB";

// A terminal's escape sequences: CSI (`ESC [` or the one-byte CSI, to its final byte), OSC,
// DCS, SOS, PM and APC strings (to BEL or ST, or the text's end), and the two-byte ones.
const ESCAPES = new RegExp([
  "(?:\\x1b\\[|\\x9b)[0-?]*[ -/]*[@-~]",
  "(?:\\x1b[\\]PX^_]|[\\x90\\x98\\x9d\\x9e\\x9f])[^\\x07\\x1b\\x9c]*(?:\\x07|\\x1b\\\\|\\x9c|$)",
  "\\x1b[ -/]*[0-~]",
  "\\x1b",
].join("|"), "g");
// Every control character but the tab, the line break and the carriage return.
const CONTROLS = /[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]/g;

/** A shell's output as the pane draws it: the terminal's escapes and every control
 * character but line breaks and tabs taken out, and each line as its text after its last
 * carriage return, where a progress bar or a prompt wrote over it. */
export function shownTail(raw: string): string {
  return raw.replace(/\r\n/g, "\n").replace(ESCAPES, "").replace(CONTROLS, "")
    .split("\n").map((line) => line.slice(line.lastIndexOf("\r") + 1)).join("\n");
}
