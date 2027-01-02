// What a row of the list shows once it is opened in place, worked out with no DOM, no Lit
// and no request so the Node tests can read it. From `/api/session`'s answer to the lines
// drawn under the row: the newest typed message, the newest reply, the subagents, the
// `Session` line, the `Cache` line, the harness's own command for picking the session up
// again, and under them `Open`, the link to the session's page, `Resume` into Home's box
// where launcher can resume the session (for a stored copy of a cloud session, `Open in
// Claude`, its claude.ai/code link, in that place), and `Copy id`.
//
// A piece whose fact the answer does not carry is null and is not drawn. The `Cache` line,
// `Open` and `Copy id` come from the row itself, so they are there while the answer is on
// its way and when it does not come. So does a running launch's model, on the `Session`
// line, where the answer gives none: the Running table leaves it out of its line. So does the row's own message (`said`), which the
// table leaves out of its line: as `You` where it was typed, else as `Reply`, until the
// answer comes, when the read fails, and when the answer has no such piece; the answer's
// own message of that kind replaces it. `Resume` comes from launcher's
// answer, not this one: it is absent without launcher and where launcher can't resume the
// session, and nothing stands in its place. The harness command line stays; on a row that
// links `Resume` its label reads `Resume command`, so the two read apart. A row of the
// older sessions reads its session with the older sessions' key; its answer says which
// folder it was read from, and the line under `Session` says it is kept there and can't
// be resumed from there: it has neither `Resume` nor a command.
//
// Every string here goes into the page as text.

import { charCount, cutAt } from "./views.ts";
import type { FeedState } from "./views.ts";
import type { ListRow, Message, Root, SessionAnswer, SessionSubagent } from "./list-feed.ts";
import { CACHE_LABEL, CACHE_LINK } from "./clocks.ts";
import { folderWords, GONE, noticeOf, startWords, timeWords } from "./list.ts";
import type { RowSaid, RowView, StatusLine } from "./list.ts";
import type { Times } from "/m/ui/client.js";

/** A message is shown up to this many characters; the transcript has the rest. */
export const OPENED_MAX = 600;
/** How long `Copied` stands in for `Copy`, in milliseconds. */
export const COPIED_MS = 1500;

export const YOU = "You";
export const REPLY = "Reply";
export const SUBAGENTS = "Subagents";
export const SESSION = "Session";
export const RESUME = "Resume";
/** The command line's label on a row that also links `Resume` into Home's box, so the two
 * read apart: one copies the harness's command, the other resumes through Moxi. */
export const RESUME_COMMAND = "Resume command";
export const COPY = "Copy";
export const COPIED = "Copied";
export const COPY_ID = "Copy id";
export const OPEN_PAGE = "Open";
/** The link a stored cloud copy's opened row shows where another row shows `Resume`. */
export const OPEN_IN_CLAUDE = "Open in Claude";
/** The line under an older session's facts: where it is kept, and that no harness picks
 * it up from there. */
export function keptLine(root: string, home: string | null): string {
  return `Kept in ${folderWords(root, home)}. It can't be resumed from there.`;
}

/** The kept line for an answer read from a folder kept for older sessions; null for any
 * other. */
export function keptOf(answer: { archive_root?: string } | null | undefined, home: string | null): string | null {
  const root = answer?.archive_root;
  return typeof root === "string" && root !== "" ? keptLine(root, home) : null;
}

/** What an opened row says before its answer. */
export const OPENED_WAITING = "Reading the session…";

/** One message of an opened row: its time and its text on one run of lines. */
export interface SaidView {
  /** `You` or `Reply`. */
  label: string;
  time: string | null;
  text: string;
}

/** One subagent of an opened row. */
export interface SubagentView {
  /** What it was asked to do; without that its type, and without either `Subagent`. */
  name: string;
  /** Dim, after the name: its type and when it ran (`Explore · 07:58 to 08:01`). */
  facts: string | null;
  /** Dim, on a line of its own: the newest thing it said. */
  last: string | null;
}

/** An opened row as it is drawn, top to bottom. A null is a piece that is not drawn. */
export interface OpenedView {
  /** That the answer is on its way, or why there is none. */
  status: StatusLine | null;
  prompt: SaidView | null;
  reply: SaidView | null;
  subagents: {
    label: string;
    items: SubagentView[];
    /** For Codex, when part of its sessions could not be read: the subagents listed may
     * not be all of them. */
    notice: string | null;
  } | null;
  session: {
    label: string;
    /** `claude · claude-sonnet-5-5`. */
    lead: string;
    /** Dim: `today 07:40 to 08:55`. */
    rest: string | null;
  } | null;
  /** Dim, under the `Session` line, for a session read from a folder kept for older
   * sessions: `Kept in ~/old. It can't be resumed from there.` */
  kept: string | null;
  /** The row's cache, as its fact at the right of line one says it, with a link to cache's
   * page where cache's page can be shown. */
  cache: {
    label: string;
    /** `warm until 19:12`, `cold since 18:35`. */
    value: string;
    /** Dim, after the value: `kept warm while 1 agent works`. */
    tail: string | null;
    /** The link's words; null with no link. */
    link: string | null;
  } | null;
  resume: {
    label: string;
    /** The harness's command, the text `Copy` copies. */
    command: string;
    /** Dim, under the command: `run it in ~/code/proj-a`; a folder that is not under the
     * account's home folder as it is. */
    where: string | null;
    copy: string;
  } | null;
  /** The link to the session's page, `Open`; null for a harness the page has no view for. */
  transcript: { text: string; route: string } | null;
  /** The link that opens Home's box on this session. Null where launcher can't resume it. */
  box: { text: string; route: string } | null;
  /** A stored cloud copy's claude.ai/code link, `Open in Claude`, drawn where `box` is;
   * null on every other row. */
  cloud: { text: string; href: string } | null;
  copyId: { text: string; id: string };
}

/** The route that opens Home's box on `session`. Launcher owns the address; this is the
 * path the page asks the shell to open. */
export function boxResumeRoute(session: string): string {
  return `box/resume/${encodeURIComponent(session)}`;
}

/** A message's text as an opened row shows it: runs of whitespace made one space, cut at
 * `OPENED_MAX` characters. A text that was cut, here or by the page server, ends with an
 * ellipsis. Null for a message with no text. */
export function saidText(message: Message | null | undefined): string | null {
  if (message === null || message === undefined || typeof message.text !== "string") return null;
  const text = message.text.replace(/\s+/g, " ").trim();
  if (text === "") return null;
  if (charCount(text) > OPENED_MAX) return `${cutAt(text, OPENED_MAX).trimEnd()}…`; // noqa: MX7 -- cutAt cuts text
  return message.truncated === true ? `${text}…` : text;
}

/** The row's own message as the opened row shows it, under `label`. */
function rowSaid(label: string, message: RowSaid, on: string, today: string, times: Times): SaidView | null {
  return said(label, { at: message.at, text: message.text, truncated: false }, on, today, times);
}

function said(label: string, message: Message | null | undefined, on: string, today: string, times: Times): SaidView | null {
  const text = saidText(message);
  if (text === null || message === null || message === undefined) return null;
  return { label, time: typeof message.at === "number" ? timeWords(message.at, on, today, times) : null, text };
}

/**
 * From when to when, beside something of the day `on`: `07:58 to 08:01`. Each end says
 * its day when the reader could not tell it: the start when it is not of `on`, the end
 * when it is not of the start's day (`yesterday 22:25 to today 00:10`). With one end not
 * read, the other alone: `started 07:58`, `last change 08:01`. Null with neither.
 */
export function spanWords(start: number | null, end: number | null, on: string, today: string,
                          times: Times): string | null {
  const from = typeof start === "number" ? timeWords(start, on, today, times) : null;
  if (typeof end !== "number") return from !== null ? `started ${from}` : null;
  if (typeof start !== "number" || from === null) return `last change ${timeWords(end, on, today, times)}`;
  const to = times.day(end) === times.day(start) ? times.clock(end) : startWords(end, today, times);
  return `${from} to ${to}`;
}

const label = (value: unknown): string | null =>
  typeof value === "string" && value.trim() !== "" ? value.replace(/\s+/g, " ").trim() : null;

/** One subagent's lines. */
export function subagentView(sub: SessionSubagent, on: string, today: string, times: Times): SubagentView {
  const description = label(sub.description);
  const type = label(sub.agent_type);
  const span = spanWords(sub.started ?? null, sub.last_at ?? null, on, today, times);
  const facts = [description !== null ? type : null, span].filter((one): one is string => one !== null);
  return {
    name: description ?? type ?? "Subagent",
    facts: facts.length > 0 ? facts.join(" · ") : null,
    last: label(sub.last),
  };
}

/** The `Session` line: the harness as its id and the model, then from the start to the
 * last change, each with its day. A part that was not read is left out. */
export function sessionLine(answer: Pick<ListRow, "harness" | "model" | "started" | "changed">, today: string,
                            times: Times): { lead: string; rest: string | null } {
  const model = label(answer.model);
  return {
    lead: model !== null ? `${answer.harness} · ${model}` : answer.harness,
    // No day stands beside this line, so both ends say theirs.
    rest: spanWords(answer.started ?? null, answer.changed ?? null, "", today, times),
  };
}

/** What an opened row says about the read of its session: nothing once the read gave an
 * answer and no later one failed; that it is reading, before the first; else why there is
 * no answer. An answer read before a failure stays drawn under the line. */
export function openedStatus(feed: FeedState<unknown> | null): StatusLine | null {
  if (feed === null) return { state: "waiting", line: OPENED_WAITING };
  if (feed.gone) return { state: "gone", line: GONE };
  if (feed.refused !== null) return { state: "refused", line: `Moxi couldn't read the session: ${feed.refused}` };
  if (feed.failure !== null) return { state: "failed", line: `Moxi couldn't read the session: ${feed.failure.why}` };
  if (feed.value === null) return { state: "waiting", line: OPENED_WAITING };
  return null;
}

/**
 * An opened row as it is drawn, from the row and the read of its session.
 *
 * `You` is the session's newest typed message and `Reply` the model's newest message
 * after it; a session a program started shows no `You`. `Subagents` lists the ones the
 * answer carries and says nothing of how many more there are: the transcript lists them
 * all.
 *
 * The row's own message (`row.said`) stands as `You` when it was typed, else as `Reply`,
 * before the answer, when the read fails, and when the answer carries no message of that
 * kind. A session a program started has no message of the row's own.
 *
 * The `Session` line names the model the answer gives, else the launch's (`row.model`);
 * with no answer, it stands for a running launch with its model alone, as the harness
 * and the model.
 *
 * The `Cache` line is the row's own (`row.cache`), linked to cache's page with
 * `cacheLink`. `resumable` says launcher can resume the session, which draws `Resume`
 * into Home's box. A stored copy of a cloud session has no `Resume` and no command: its
 * link, from the answer or else the row, is `Open in Claude`.
 *
 * `roots` are the list's harnesses whose sessions were not all read. A Codex session's
 * subagents are found by reading every Codex session, so when part of those could not be
 * read the line that says so stands under the subagents.
 */
export function openedView(row: RowView, feed: FeedState<SessionAnswer> | null,
                           { today, times, roots = [], cacheLink = false, resumable = false }:
                           { today: string; times: Times; roots?: Root[]; cacheLink?: boolean; resumable?: boolean }):
                           OpenedView {
  const answer = feed?.value ?? null;
  const heldIn = answer?.held_in ?? row.heldIn ?? "live";
  const canBox = resumable && heldIn === "live";
  const link = typeof answer?.link === "string" && answer.link !== "" ? answer.link : row.link ?? null;
  const view: OpenedView = {
    status: openedStatus(feed),
    prompt: null,
    reply: null,
    subagents: null,
    session: null,
    kept: null,
    cache: row.cache === null ? null
      : { label: CACHE_LABEL, value: row.cache.value, tail: row.cache.tail, link: cacheLink ? CACHE_LINK : null },
    resume: null,
    transcript: row.route !== null ? { text: OPEN_PAGE, route: row.route } : null,
    box: canBox ? { text: RESUME, route: boxResumeRoute(row.session) } : null,
    cloud: heldIn === "cloud" && link !== null ? { text: OPEN_IN_CLAUDE, href: link } : null,
    copyId: { text: COPY_ID, id: row.session },
  };
  const own = row.said;
  const ownPrompt = own !== null && own.you ? rowSaid(YOU, own, row.on, today, times) : null;
  const ownReply = own !== null && !own.you ? rowSaid(REPLY, own, row.on, today, times) : null;
  view.prompt = ownPrompt;
  view.reply = ownReply;
  if (answer === null) {
    if (row.model !== null) {
      const launch = { harness: row.harness, model: row.model, started: null, changed: null };
      view.session = { label: SESSION, ...sessionLine(launch, today, times) };
    }
    return view;
  }
  view.prompt = (answer.by_program === true ? null : said(YOU, answer.prompt, row.on, today, times)) ?? ownPrompt;
  view.reply = said(REPLY, answer.reply, row.on, today, times) ?? ownReply;
  if (answer.subagents !== null && answer.subagents.length > 0) {
    const unread = answer.harness === "codex"
      ? roots.find((root) => root.harness === "codex" && root.reason === null
                             && typeof root.parts === "number" && root.parts > 0)
      : undefined;
    view.subagents = {
      label: SUBAGENTS,
      items: answer.subagents.map((sub) => subagentView(sub, row.on, today, times)),
      notice: unread !== undefined ? noticeOf(unread).line : null,
    };
  }
  const model = label(answer.model) ?? row.model;
  view.session = { label: SESSION, ...sessionLine({ ...answer, model }, today, times) };
  view.kept = keptOf(answer, answer.home);
  if (view.kept !== null) view.box = null;
  if (heldIn === "live" && view.kept === null && answer.resume !== null && answer.resume.command !== "") {
    const folder = label(answer.resume.folder);
    view.resume = {
      label: view.box !== null ? RESUME_COMMAND : RESUME,
      command: answer.resume.command,
      where: folder !== null ? `run it in ${folderWords(folder, answer.home)}` : null,
      copy: COPY,
    };
  }
  return view;
}

/** How many subagents an answer says its session has; null when it does not say. */
function subagentCount(answer: SessionAnswer): number | null {
  return answer.subagents !== null && typeof answer.more === "number" ? answer.subagents.length + answer.more : null;
}

/**
 * Whether an opened row's session is read again after a newer list: when the row has no
 * answer yet (the last read failed or was refused), and when the list's row for it is no
 * longer the session the answer was read from: its last change differs, or its count of
 * subagents does. Otherwise the answer stands. A row the list no longer shows (`row`
 * null) is not read, and neither is one whose read is running.
 */
export function readAgain(feed: (FeedState<SessionAnswer> & { reading?: boolean }) | null, row: ListRow | null): boolean {
  if (row === null || feed === null || feed.reading === true || feed.gone) return false;
  const answer = feed.value;
  if (answer === null) return true;
  if ((answer.changed ?? null) !== (row.changed ?? null)) return true;
  const count = subagentCount(answer);
  return count !== null && typeof row.subagents === "number" && count !== row.subagents;
}
