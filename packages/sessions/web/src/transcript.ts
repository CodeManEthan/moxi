// What the page draws above one session's transcript, worked out with no DOM, no Lit and
// no request so the Node tests can read it: the way back to the list and the session's
// name on one line, and the session's facts and `Details` on the next.
//
// The name is the list's (`rowName`), so a session is called the same thing on both
// routes: a name typed for it, else its folder and when it started. The facts are the
// opened row's `Session` line. Both come from the answer an opened row reads
// (`/api/session`), asked for the route's one session beside its turns: it carries the
// session's own row, the day the server calls today and the account's home folder, and
// it does not search every session's first lines as the list's find does, so the name is
// drawn with the turns.
//
// A session the list does not hold has no such answer: a subagent, which is not a session
// of the list, and a thread or child session another one started. Its route keeps the
// viewer's own heading and shows the header's facts in the open, as the window block does.
// A session that is not there is refused the same way, and its turns say why.
//
// Where the turns reach the session's start, a Claude Code session whose head says a
// person started it (`by_program` false) and that launcher refuses as never launched
// (`notLaunched`) says when, where and that it was started by hand: `Started today 07:40
// in harbor-infra, by hand`. Codex and OpenCode records say no such thing, so their
// sessions keep the view's plain start line, as does one whose head was not read.
//
// Every string here goes into the page as text.

import type { WindowAnswer } from "./feed.ts";
import type { SessionAnswer } from "./list-feed.ts";
import { folderWords, lastSegment, rowName, sessionPath, startWords } from "./list.ts";
import type { Times } from "/m/ui/client.js";
import { boxResumeRoute, RESUME, sessionLine } from "./opened.ts";
import { headerFields, HIDDEN, withOlder } from "./views.ts";
import type { FeedState, Field, Target } from "./views.ts";

/** The link back to the list. */
export const BACK = "Sessions";
export const DETAILS = "Details";
export const REFRESH = "Refresh";

/** The request for the facts of the one session `target` names: the opened row's, with
 * the older sessions' key when `older`. Null for a subagent, which is not a session of the
 * list. */
export function headPath(target: Target, older = false): string | null {
  return target.agent === null ? withOlder(sessionPath(target.harness, target.session), older) : null;
}

/** What stands above a transcript. A null is a piece that is not drawn. */
export interface HeadView {
  /**
   * `lines`: the list holds the session, so its name and facts are drawn and the
   * header's other facts are behind `Details`. `plain`: it does not (a subagent, a
   * session another one started, a session that is not there) or its facts could not be
   * read, so the viewer's own heading and facts are drawn. `waiting`: the facts are on
   * their way, and neither is drawn yet.
   */
  mode: "waiting" | "lines" | "plain";
  /** The link back to the list: its words and the route it goes to. */
  back: { text: string; route: string };
  /** The session as the list names it. */
  name: string | null;
  /** Dim, after a typed name: the folder's last segment. */
  where: string | null;
  /** Dim, the second line: `claude · model-1 · today 07:40 to 08:55`. */
  facts: string | null;
  /** The word that shows and hides the header's other facts. */
  details: string | null;
  refresh: string;
  /** The link that opens Home's box on this session. Null for a subagent, and where
   * launcher can't resume the session. */
  box: { text: string; route: string } | null;
  /** The account's home folder, for wording a folder among the details. */
  home: string | null;
}

/**
 * The header of `target`'s transcript, from the opened row's answer for that one session.
 *
 * The name is never the session's id and never a title its harness made up: it is the
 * name the list gives the row. The second line names the harness by its id and the
 * model, then from the start to the last change, each with its day; a part that was not
 * read is left out. `resumable` says launcher can resume the session, which draws the link
 * into Home's box on it; a subagent has none.
 */
export function headView(target: Target, feed: FeedState<SessionAnswer> | null,
                         { times, resumable = false }: { times: Times; resumable?: boolean }): HeadView {
  const answer = feed?.value ?? null;
  const view: HeadView = {
    mode: "plain",
    back: { text: BACK, route: "" },
    name: null,
    where: null,
    facts: null,
    details: null,
    refresh: REFRESH,
    box: resumable && target.agent === null ? { text: RESUME, route: boxResumeRoute(target.session) } : null,
    home: answer?.home ?? null,
  };
  if (target.agent !== null || feed === null) return view;
  if (answer === null) {
    const none = feed.gone || feed.failure !== null || feed.refused !== null;
    return { ...view, mode: none ? "plain" : "waiting" };
  }
  if (answer.harness !== target.harness || answer.session !== target.session) return view;
  const { name, where } = rowName(answer, answer.today, times);
  const line = sessionLine(answer, answer.today, times);
  return {
    ...view,
    mode: "lines",
    name,
    where,
    facts: line.rest !== null ? `${line.lead} · ${line.rest}` : line.lead,
    details: DETAILS,
  };
}

/** The header's facts as `Details` lists them: the viewer's own lines, with the
 * session's folder worded against the account's home folder. */
export function detailFields(answer: WindowAnswer, times: Times, home: string | null = null): Field[] {
  return headerFields(answer, times).map((field) =>
    (field.name === "cwd" && field.value !== HIDDEN ? { ...field, value: folderWords(field.value, home) } : field));
}

export const BY_HAND = "by hand";

/**
 * `Started today 07:40 in harbor-infra, by hand`, for the session `target` names: drawn
 * only for a Claude Code session that launcher refused as never launched (`byHand`) and
 * whose answer is that session's and says a person started it (`by_program` false, read
 * from its head). A part that was not read is left out: `Started in harbor-infra, by
 * hand`, `Started by hand`. Null otherwise.
 */
export function startedLine(target: Target, answer: SessionAnswer | null, byHand: boolean,
                            times: Times): string | null {
  if (!byHand || answer === null || target.agent !== null || target.harness !== "claude") return null;
  if (answer.harness !== target.harness || answer.session !== target.session || answer.by_program !== false) return null;
  const when = typeof answer.started === "number"
    ? ` ${startWords(answer.started, answer.today, times)}` : "";
  const where = typeof answer.folder === "string" && answer.folder !== "" ? ` in ${lastSegment(answer.folder)}` : "";
  return when === "" && where === "" ? `Started ${BY_HAND}` : `Started${when}${where}, ${BY_HAND}`;
}
