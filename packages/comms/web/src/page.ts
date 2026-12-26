// <moxi-comms-page route="...">: comms' page, in the kit's frame. Under the shell's top line,
// from top to bottom: the title `Comms` over a line of the roster's counts; the box `The
// comms daemon isn't answering` (or the roster's error) while the roster isn't up, with
// `Last read <time>` once a read had answered; the section `Agents`, one boxed table with a
// `<moxi-ui-row layout="table">` per agent name, a plain mark before each state and a
// chevron that opens it; the empty state's sentences where there is no agent; the expiry
// notices, one `<moxi-ui-notice>` by kind; the messages in a box of their own; the foot, `Comms is answering · read <time>` and `Comms settings`; then one dim line for
// each read that failed and for an address the page doesn't know.
//
// It places what the frame's model (`frame-model.ts`) and the rows' model
// (`agents-model.ts`) return and decides nothing about what is shown; every word comes from
// there and goes into the page as text. A row's lines, its `Message` act, its `Reply` act
// and its address all open it in place. With launcher installed, at the desk, a closed row
// whose top case is mail and that no session holds also offers `Launch`, which opens
// Home's box on that name, or on the seat whose comms name it is (launcher decides); on
// the phone Home seats no box. One thing is open at a time, and the page writes what is
// open into its address with `history.replaceState` (`address-model.ts`), so Back leaves
// the page. While the roster isn't up the last rows read stay, dim, with no acts,
// and none opens.
//
// An opened row (`opened-model.ts`) speaks for one address, the lead or the one pressed: the
// addresses it can speak for, `Cache`, the address's queue in full (`Held`, `Waiting`,
// `Unread`, each message cut at four lines with `Show all`), `Waits on` with `Thread`,
// `Directs`, `Directed by`, the send box (comms' `send` block, `send.ts`, on `box-model.ts`),
// and `Details` folded at its foot.
// The box checks how a message would go as it opens and when its posture or `Deliver`
// changes, sends once, and offers `Take back` on each of the operator's messages the books
// can still take back; after either act the mail state and the queue are read again. A box set to
// answer a message quotes it, and the row's `Message` act clears that.
//
// Under the agents, the messages (`today-model.ts`): `Today`, newest first, each with `Open`
// for its thread; `Earlier today · N more · Show`, which adds thirty; and `Before today ·
// N messages, back to <day> · Show`, which adds that day under its own label and moves down.
// A thread (`thread-model.ts`) opens in place under the newest message row between its two
// addresses, that row's act then `Close`; when the lists show none, it opens as a group of
// its own above them. It reads its last six, `Show earlier` adds twenty, and it is read
// again with the mail, above the newest message it holds.
//
// It reads `/api/roster`, then follows the topic `roster`. It reads `/api/mail-state`,
// today's `/api/messages` and the opened address's `/api/queue` with them, when it opens, when the roster's waiting mail
// or its bound names change, when its tab is shown again and every 30 s while the tab is
// visible, and after a send or a take-back; a newly opened address's queue is read at once.
// `/api/notices` is read on the same cadence and shown as `Expiry notices`: the copies whose
// owner refused them as one failure notice, the rest as one waiting notice, each folding its
// list, newest first.
// Today's read takes as many messages as the page shows, so a refresh leaves no gap; each
// day before today the page added is read again from its cursor, as many as it shows, so
// every message shown carries its read state as the books hold it now.
//
// With launcher installed it reads launcher's `/api/running` when it opens, when the roster
// changes, when its tab is shown again and every 30 s while the tab is visible, and joins
// each running launch to its bound address (`launched-model.ts`): where it runs, its cache
// fact, and the `Session` line with the model and effort the launch was started with.
//
// With sessions installed it reads sessions' `/api/session` for each live address with a
// session id and a harness that launcher gives no where (`session-model.ts`), once
// launcher's read has answered when launcher is installed: on every roster value, after
// each read of launcher's, and every 30 s while the tab is visible, asking each session
// once (a read that gave nothing, again after 30 s), and again each time its row is opened,
// what it held staying drawn until the answer. Its header gives the row's where when
// launcher gives none, and the opened row's `Session` line when launcher's join gives none.
//
// With turns installed, while a send box is open, it reads turns' `/api/sessions` with each
// check the box runs, when the roster changes, when its tab is shown again and every 30 s
// while the tab is visible, and joins each session whose turn is open to its bound address
// by session id (`turns-model.ts`): a message the dry-run line delivers live to it says the
// recipient is working and reads it when its turn ends. A read that fails leaves no join.
//
// With projects installed, while `Other names` holds an idle name, it reads projects'
// `/api/projects` when one first shows there, when its tab is shown again and every 30 s
// while the tab is visible, and matches each idle name to the projects it leads
// (`leads-model.ts`): its shown row says `leads <key>` on line two. A read that fails, or a
// name that leads nothing, says nothing.

import { css, html, LitElement, nothing } from "lit";
import { ifDefined } from "lit/directives/if-defined.js";
import { repeat } from "lit/directives/repeat.js";
import { api, gateway, installed, kitStyles, navigate, subscribe, times, WaitClock } from "/m/ui/client.js";

import { addressWrite, NOTHING_OPEN, parseAddress, sameAddress, threadAddress } from "./address-model.ts";
import type { Address } from "./address-model.ts";
import { countsOf, launchRoute, markOf, operatorAddresses, parseMailState, parsePageRoster } from "./agents-model.ts";
import type { Act, MailState, Owed, PageRoster } from "./agents-model.ts";
import { SendBox, TAKE_BACK } from "./box-model.ts";
import { failureWhy, Feed, parseRoster } from "./feed.ts";
import type { RosterRow } from "./feed.ts";
import {
  ACT_WORDS, CLOSE, COPIED, COPIED_MS, COPY, DOWN_LABEL, frameModel, LAUNCH_FROM_HOME, READING, READING_AFTER_MS,
  OTHER_NAMES, otherNamesWords, otherWhere, readLine, SETTINGS_LINK, SETTINGS_ROUTE, THREAD_LABEL,
} from "./frame-model.ts";
import type { Down, Empty, Frame, FrameRow, Placed } from "./frame-model.ts";
import type { OtherName } from "./agents-model.ts";
import { joinRunning, parseRunning, RUNNING_PATH, runningLine, SESSIONS_LINK } from "./launched-model.ts";
import type { Running } from "./launched-model.ts";
import { byHim, parseQueue } from "./messages-model.ts";
import { noticeGroups, parseNotices } from "./notices-model.ts";
import type { Notices } from "./notices-model.ts";
import { headerOf, isDue, keyOf, parseSessionHeader, rereadable, rereadAnswered, sessionLine, sessionOf, sessionPath,
  sessionWhere, wantedSessions } from "./session-model.ts";
import type { SessionKey, SessionRead } from "./session-model.ts";
import type { Queue } from "./messages-model.ts";
import { COPY_ID, DETAILS, HELP, openedAgent, SHOW_ALL, THREAD_LINK } from "./opened-model.ts";
import type { Line } from "./opened-model.ts";
import type { Said } from "./words.ts";
import {
  authorIn, EARLIER_TODAY, FIRST, joined, messagesPath, messagesView, MORE, OPEN, parseMessagesAnswer, reread,
  rereadPaths, SHOW, todayOf,
} from "./today-model.ts";
import type { Messages, ReadDay } from "./today-model.ts";
import { ALL_MAIL_WITH, between, COPY_LAST_ID, SHOW_EARLIER, ThreadReads, threadView } from "./thread-model.ts";
import { openTurns, TURNS_PATH, workingIn } from "./turns-model.ts";
import { projectsLedBy, leadsWords, PROJECTS_PATH, wantsLeads } from "./leads-model.ts";
import { newestDay, whenWords } from "./words.ts";
import { CommsSend, SAID_STYLES, saidLine } from "./send.ts";

const TAG = "moxi-comms-page";
const TICK_MS = 1000;
/** How often the mail state is read while the tab is visible. */
export const MAIL_EVERY_MS = 30_000;

// The kit's frame: the title and its counts, the agents as one boxed table with a mark before
// each state, the expiry notices framed by kind, and the other parts each in a box of its
// own. State colour is on the marks and the notices' icons alone.
const STYLES = css`
  :host { display: block; min-width: 0; color: var(--moxi-text); font-family: var(--moxi-font-sans); font-size: 14px;
          line-height: 20px; }
  * { box-sizing: border-box; outline-color: var(--moxi-accent); }
  p { margin: 0; }
  button { font: inherit; color: inherit; background: none; border: 0; padding: 0; margin: 0; cursor: pointer;
           text-align: left; }
  a { color: inherit; text-decoration: none; }
  :focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: 2px; }
  code { font: 12px/18px var(--moxi-font-mono); color: var(--moxi-text); }

  .waiting { padding: 12px 2px 0; color: var(--moxi-text-dim); }
  .grps { margin-top: 16px; border-top: 1px solid var(--moxi-border); }
  .moxi-box > .grps { margin-top: 0; border-top: 0; }
  .moxi-box > .grps > .grp:last-child { border-bottom: 0; }
  .moxi-box > .grps .grp { padding: 5px 12px; }
  .notices { display: grid; gap: 8px; }
  .notices ul { margin: 0; padding: 0 0 0 18px; }
  .notices li { overflow-wrap: anywhere; }
  /* The roster's columns: Name, State, Where, Mail and cache, the acts. Where goes first under
     960 px; at 720 px and under each row is a card. The shares are the room each one's words of
     today take in a wide font as well as a narrow one, so from 1024 px a row is one line; only a
     day beside a time, or a rarer state's longer words, wraps it. */
  .agents { --moxi-row-columns: minmax(0, 1.54fr) minmax(0, 2.72fr) minmax(0, 2.42fr) minmax(0, 2.06fr) 160px; }
  @container (max-width: 959px) {
    .agents { --moxi-row-columns: minmax(0, 1.4fr) minmax(0, 2.7fr) minmax(0, 2fr) 160px; }
    .agents .c-where { display: none; }
  }
  .agents [slot="cell"] { min-width: 0; overflow-wrap: anywhere; }
  .agents .c-name { color: var(--moxi-text); }
  .agents .c-state, .agents .c-where, .agents .c-fact { color: var(--moxi-text-dim); }
  .agents .c-state .moxi-state { display: inline; }
  .agents .c-state moxi-ui-mark { margin-right: 6px; }
  .agents .moxi-need { color: var(--moxi-text); }
  .agents .c-acts { display: flex; flex-wrap: wrap; gap: 4px 6px; justify-content: flex-end; }
  .agents .det { margin-top: 0; }
  .grp { display: grid; grid-template-columns: 96px minmax(0, 1fr); border-bottom: 1px solid var(--moxi-border);
         padding: 5px 2px; }
  .grp .gk { color: var(--moxi-text-dim); padding-top: 7px; }
  .grp .gl { grid-column: 2; min-width: 0; }
  moxi-ui-row[open] + moxi-ui-row { padding-top: 3px; }
  .do { font-size: 13px; line-height: 18px; color: var(--moxi-text-dim); }
  /* The last rows read while the daemon isn't answering: every word dim. */
  .stale moxi-ui-row { --moxi-text: var(--moxi-text-dim); }

  .down { padding: 7px 0; }
  .down .l1 { font-weight: 600; overflow-wrap: anywhere; }
  .down .l2 { display: flex; justify-content: space-between; align-items: baseline; gap: 14px; font-size: 13px;
              line-height: 18px; color: var(--moxi-text-dim); }
  .down .l2 button { flex: none; color: var(--moxi-text); }
  .note { font-size: 13px; line-height: 18px; color: var(--moxi-text-dim); padding: 12px 2px 0; }

  .det { margin: 9px 0 3px; padding: 8px 0 0; border-top: 1px solid var(--moxi-border); font-size: 13px; line-height: 18px;
         cursor: auto; }
  .det .r { display: grid; grid-template-columns: 92px minmax(0, 1fr) auto; padding: 3px 0; align-items: baseline; }
  .det .k, .det .d { color: var(--moxi-text-dim); }
  .det .f { min-width: 0; overflow-wrap: anywhere; }
  .det .x { color: var(--moxi-text-dim); padding-left: 18px; }
  .det .pick { color: var(--moxi-text-dim); margin-right: 14px; }
  .det .pick[aria-pressed="true"] { color: var(--moxi-text); }
  .det .msg { white-space: pre-wrap; overflow-wrap: anywhere; }
  .det .msg.cut { display: -webkit-box; -webkit-line-clamp: 4; -webkit-box-orient: vertical; overflow: hidden; }
  .det .note { padding: 3px 0 3px 92px; }
  .det .foot { display: flex; flex-wrap: wrap; gap: 4px 18px; padding: 9px 0 0 92px; }
  .det .foot button, .det .r button { font-size: 13px; line-height: 18px; }
  .det .help { padding: 3px 0 0 92px; color: var(--moxi-text-dim); }
  .det .foot.flush { padding-left: 0; }
  .det .foot.flush button:not(.d) { color: var(--moxi-text); }

  /* A thread, opened in place under a message row: the header, then each message's line
     and its text, a rule between two. */
  .thr .cap { color: var(--moxi-text-dim); padding: 1px 0 5px; overflow-wrap: anywhere; }
  .thr .note { padding: 3px 0; }
  .thr .day { padding: 8px 0 6px; color: var(--moxi-text-dim); }
  .thr .day button { color: var(--moxi-text); }
  .thr .day button:disabled { color: var(--moxi-text-dim); cursor: default; }
  .thr .tm { padding: 7px 0 6px; }
  .thr .tm + .tm, .thr .day + .tm { border-top: 1px solid var(--moxi-border); }
  .thr .h { overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
  .thr .h .d { color: var(--moxi-text-dim); }
  .thr .tm .msg { font-size: 14px; line-height: 20px; margin-top: 2px; max-width: 540px; }
  .thr .tm > button { font-size: 13px; line-height: 18px; color: var(--moxi-text-dim); }

  .msgs moxi-ui-row + moxi-ui-row { margin-top: 2px; }
  .one { display: flex; justify-content: space-between; align-items: baseline; gap: 14px; padding: 7px 0;
         color: var(--moxi-text-dim); }
  .one button { flex: none; color: var(--moxi-text); }
  .one button:disabled { color: var(--moxi-text-dim); cursor: default; }
  .one .cut { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }

  .quietline { font-size: 15px; line-height: 20px; font-weight: 600; padding: 16px 16px 4px; }
  .first { color: var(--moxi-text-dim); line-height: 1.6; padding: 0 16px 16px; }
  .first p { max-width: 640px; }
  .first p + p { margin-top: 10px; }
  .first .x { color: var(--moxi-text); border-bottom: 1px solid var(--moxi-border); }
  .first button.x { line-height: inherit; }

  .others { margin-bottom: var(--moxi-space-6); }
  .cfoot { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 2px 14px; font-size: 13px; line-height: 18px;
           color: var(--moxi-text-dim); padding: 12px 2px 0; }
  .cfoot a, .cfoot span { flex: none; max-width: 100%; }
  .last { font-size: 13px; line-height: 18px; padding: 12px 2px 0; overflow-wrap: anywhere; color: var(--moxi-text-dim); }

  @media (max-width: 720px) {
    .grp { display: block; padding: 4px 0 6px; }
    .grp .gk { padding-top: 9px; font-size: 13px; }
    .cfoot { padding-top: 14px; }
    .agents .c-acts { justify-content: flex-start; }
  }
`;

/** The key of what the mail state follows on the roster: its waiting mail and bound names. */
function mailKey(value: PageRoster): string {
  return JSON.stringify([value.waiting.map((entry) => [entry.qualified, entry.count, entry.since]),
                         value.rows.filter((row) => row.live).map((row) => row.qualified)]);
}

export class CommsPage extends LitElement {
  static styles = [kitStyles, SAID_STYLES, STYLES];

  static properties = {
    route: { type: String },
    tick: { state: true },
  };

  route = "";
  tick = 0;
  #feed: Feed<PageRoster> | null = null;
  #mail: Feed<MailState> | null = null;
  #notices: Feed<Notices> | null = null;
  /** Today's read, and what the page shows of today and of the days before it added. */
  #messages: Feed<Messages> | null = null;
  #todayRead: ReadDay | null = null;
  #days: ReadDay[] = [];
  /** The `Show` whose read is out, and the line of one that failed. */
  #showing: string | null = null;
  #showFailed: string | null = null;
  /** The days before today are being read again, and the line of a read that failed. */
  #rereading = false;
  #rereadFailed: string | null = null;
  /** The opened row's address, and the read of its rows in the books. */
  #queueFor: string | null = null;
  #queue: Feed<Queue> | null = null;
  /** The address the row opened in the last drawing speaks for. */
  #drawnTo: string | null = null;
  /** The thread opened in the last drawing, and its reads. */
  #drawnThread: { a: string; b: string | null } | null = null;
  #thread: ThreadReads | null = null;
  #details = false;
  /** The ids of the messages cut at four lines, and those shown in full. */
  #cut = new Set<string>();
  #whole = new Set<string>();
  /** The last roster that was up, and its time on the server's clock. */
  #kept: { value: PageRoster; at: number } | null = null;
  #taken: PageRoster | null = null;
  #mailKey: string | null = null;
  #today: string | null = null;
  #at: Address = NOTHING_OPEN;
  #placed: Placed | null = null;
  /** The first read's wait, for its `Reading…`. */
  #waited = new WaitClock(READING_AFTER_MS);
  /** The opened row's send box, and the message the frame set it to answer. */
  #box: SendBox | null = null;
  #boxReplyId: string | null = null;
  #drawnReply: Owed | null = null;
  /** The box takes the focus once it is drawn: the row was opened by `Message` or `Reply`. */
  #focusBox = false;
  /** Launcher's running launches and the line of its read that failed, with launcher
   * installed; whether a read of them is out, and whether another is wanted after it. */
  #running: Running | null = null;
  #runningLine: string | null = null;
  #runningOut = false;
  #runningAgain = false;
  /** A read of launcher's running launches has answered, ok or not. */
  #runningAnswered = false;
  /** sessions' header of each session read, by `keyOf`, with sessions installed. */
  #sessionReads = new Map<string, SessionRead>();
  /** The sessions whose header read has answered at least once, so a read asked again
   * (`AGAIN_MS`) holds no line open for its answer. */
  #sessionsAnswered = new Set<string>();
  /** The session of the row opened in the last drawing, the one last asked again for an
   * opened row (by `keyOf`), and the reads asked again that are out. */
  #drawnSession: SessionKey | null = null;
  #sessionFor: string | null = null;
  #sessionAgain = new Set<string>();
  /** The session ids whose turn turns' last read found open, with turns installed and a
   * box open; whether a read of them is out, and whether another is wanted after it. */
  #openTurns: ReadonlySet<string> | null = null;
  #turnsOut = false;
  #turnsAgain = false;
  /** The keys of the projects each name leads, from projects' last read, with projects
   * installed; whether the last drawing held an idle name in `Other names`, whether it was
   * read for since, whether a read is out, and whether another is wanted after it. */
  #leads: ReadonlyMap<string, readonly string[]> | null = null;
  #leadsWanted = false;
  #leadsAsked = false;
  #leadsOut = false;
  #leadsAgain = false;
  /** Which copy act reads `Copied`. */
  #copied: string | null = null;
  #stop: (() => void) | null = null;
  #tickTimer: ReturnType<typeof setInterval> | undefined;
  #mailTimer: ReturnType<typeof setInterval> | undefined;
  #copyTimer: ReturnType<typeof setTimeout> | undefined;

  #shown = (): void => {
    if (document.visibilityState !== "visible") return;
    void this.#feed?.refresh();
    this.#readMail();
    void this.#readRunning();
    this.#readSessions();
    void this.#readTurns();
    void this.#readLeads();
  };

  /** Reads the mail state again, with today's messages, the days before today the page
   * added and the opened row's queue. */
  #readMail(): void {
    void this.#mail?.refresh();
    void this.#notices?.refresh();
    void this.#messages?.refresh();
    void this.#rereadDays();
    void this.#queue?.refresh();
    void this.#thread?.refresh();
  }

  /** Reads launcher's running launches, with launcher installed; one read at a time, and
   * one more after it when asked meanwhile. A read that fails leaves no join, so the rows
   * say what comms knows. */
  async #readRunning(): Promise<void> {
    if (!installed("launcher")) return;
    if (this.#runningOut) {
      this.#runningAgain = true;
      return;
    }
    this.#runningOut = true;
    try {
      do {
        this.#runningAgain = false;
        const result = await api("launcher", RUNNING_PATH);
        if (!this.isConnected) return;
        const value = result.status === 200 ? parseRunning(result.data) : null;
        this.#running = value;
        this.#runningLine = runningLine(result.status, value);
        this.#runningAnswered = true;
        this.requestUpdate();
      } while (this.#runningAgain);
    } finally {
      this.#runningOut = false;
    }
    this.#readSessions();
  }

  /** Reads sessions' header of each live address's session that launcher gives no where and
   * that is due (`isDue`), with sessions installed and, with launcher installed, once
   * launcher's read has answered. Each read on its own; a read that fails shows nothing. */
  #readSessions(): void {
    if (!installed("sessions")) return;
    if (installed("launcher") && !this.#runningAnswered) return;
    const rows = this.#kept?.value.rows ?? [];
    const launched = installed("launcher") ? joinRunning(this.#running, rows, this.#when) : null;
    const now = Date.now();
    for (const key of wantedSessions(rows, launched)) {
      const held = keyOf(key);
      if (!isDue(this.#sessionReads.get(held), now)) continue;
      this.#sessionReads.set(held, { state: "out" });
      void api("sessions", sessionPath(key)).then((result) => {
        if (!this.isConnected) return;
        const header = result.status === 200 ? parseSessionHeader(result.data, key) : null;
        this.#sessionReads.set(held, { state: "read", header, at: Date.now() });
        this.#sessionsAnswered.add(held);
        this.requestUpdate();
      }, () => {
        this.#sessionReads.set(held, { state: "read", header: null, at: Date.now() });
        this.#sessionsAnswered.add(held);
        this.requestUpdate();
      });
    }
  }

  /** Asks sessions again for an opened row's session that has answered before, so a name
   * typed in the harness since reaches its `Session` line; what was held stays drawn while
   * it is out, and a read that fails takes nothing away (`rereadAnswered`). */
  #rereadSession(key: SessionKey): void {
    const held = keyOf(key);
    if (!installed("sessions") || !rereadable(this.#sessionReads.get(held)) || this.#sessionAgain.has(held)) return;
    this.#sessionAgain.add(held);
    void api("sessions", sessionPath(key)).then((result) => {
      if (!this.isConnected) return;
      const header = result.status === 200 ? parseSessionHeader(result.data, key) : null;
      this.#sessionReads.set(held, rereadAnswered(this.#sessionReads.get(held), header, Date.now()));
      this.requestUpdate();
    }, () => undefined).finally(() => this.#sessionAgain.delete(held));
  }

  /** Reads which sessions have a turn open, with turns installed and a send box open; one
   * read at a time, and one more after it when asked meanwhile. A read that fails leaves no
   * session working. */
  async #readTurns(): Promise<void> {
    if (!installed("turns") || this.#box === null) return;
    if (this.#turnsOut) {
      this.#turnsAgain = true;
      return;
    }
    this.#turnsOut = true;
    try {
      do {
        this.#turnsAgain = false;
        const result = await api("turns", TURNS_PATH);
        if (!this.isConnected) return;
        this.#openTurns = result.status === 200 ? openTurns(result.data) : null;
        this.requestUpdate();
      } while (this.#turnsAgain);
    } finally {
      this.#turnsOut = false;
    }
  }

  /** Reads which projects each name leads, with projects installed and an idle name in
   * `Other names`; one read at a time, and one more after it when asked meanwhile. A read
   * that fails leaves no name leading anything. */
  async #readLeads(): Promise<void> {
    if (!installed("projects") || !this.#leadsWanted) return;
    if (this.#leadsOut) {
      this.#leadsAgain = true;
      return;
    }
    this.#leadsOut = true;
    try {
      do {
        this.#leadsAgain = false;
        const result = await api("projects", PROJECTS_PATH);
        if (!this.isConnected) return;
        this.#leads = result.status === 200 ? projectsLedBy(result.data) : null;
        this.requestUpdate();
      } while (this.#leadsAgain);
    } finally {
      this.#leadsOut = false;
    }
  }

  /** Reads again each message the page shows of the days before today, so their read
   * states and `taken back` follow the books as today's do. One at a time. */
  async #rereadDays(): Promise<void> {
    if (this.#rereading || this.#days.length === 0) return;
    this.#rereading = true;
    try {
      const days = this.#days;
      const reads = await Promise.all(days.map(async (read) => {
        const results = await Promise.all(rereadPaths(read).map((path) => api("comms", path)));
        const values = results.map((result) => (result.status === 200 ? parseMessagesAnswer(result.data) : null));
        const failed = values.findIndex((value) => value === null || value.state !== "up");
        if (failed >= 0) {
          const why = values[failed]?.detail ?? failureWhy(results[failed].status);
          return { day: read.day, fresh: null, why };
        }
        return { day: read.day, fresh: values.flatMap((value) => value?.messages ?? []), why: null };
      }));
      const why = reads.find((one) => one.why !== null)?.why ?? null;
      this.#rereadFailed = why === null ? null : `The messages can't be read: ${why.replace(/\.$/, "")}.`;
      this.#days = this.#days.map((read) => {
        const fresh = reads.find((one) => one.day === read.day)?.fresh ?? null;
        return fresh === null ? read : reread(read, fresh);
      });
    } finally {
      this.#rereading = false;
      this.requestUpdate();
    }
  }

  connectedCallback(): void {
    super.connectedCallback();
    this.#waited.start(() => this.requestUpdate());
    const feed = new Feed<PageRoster>(() => api("comms", "api/roster"), (data) => parsePageRoster(data, parseRoster),
                                      () => this.#rosterRead());
    this.#feed = feed;
    this.#mail = new Feed<MailState>(() => api("comms", "api/mail-state"), parseMailState, () => {
      this.#today = newestDay(this.#today, this.#mail?.value?.today ?? null);
      this.requestUpdate();
    }, { clocked: false });
    this.#notices = new Feed<Notices>(() => api("comms", "api/notices"), parseNotices,
                                      () => this.requestUpdate(), { clocked: false });
    void feed.refresh().then(() => {
      if (this.#feed === feed) this.#stop = subscribe("comms", "roster", (data) => feed.topic(data));
    });
    const messages = new Feed<Messages>(
      () => api("comms", messagesPath({ limit: Math.max(FIRST, this.#todayRead?.messages.length ?? 0) })),
      parseMessagesAnswer, () => {
        this.#today = newestDay(this.#today, messages.value?.today ?? null);
        this.#todayRead = todayOf(messages);
        this.requestUpdate();
      }, { clocked: false });
    this.#messages = messages;
    void this.#mail.refresh();
    void this.#notices.refresh();
    void messages.refresh();
    void this.#readRunning();
    document.addEventListener("visibilitychange", this.#shown);
    this.#tickTimer = setInterval(() => { this.tick += 1; }, TICK_MS);
    this.#mailTimer = setInterval(() => {
      if (document.visibilityState !== "visible") return;
      this.#readMail();
      void this.#readRunning();
      this.#readSessions();
      void this.#readTurns();
      void this.#readLeads();
    }, MAIL_EVERY_MS);
  }

  disconnectedCallback(): void {
    super.disconnectedCallback();
    this.#feed?.close();
    this.#mail?.close();
    this.#notices?.close();
    this.#messages?.close();
    this.#messages = null;
    this.#queue?.close();
    this.#thread?.close();
    this.#thread = null;
    this.#box?.close();
    this.#box = null;
    this.#feed = this.#mail = this.#queue = null;
    this.#notices = null;
    this.#queueFor = null;
    this.#sessionFor = null;
    this.#stop?.();
    this.#stop = null;
    document.removeEventListener("visibilitychange", this.#shown);
    clearInterval(this.#tickTimer);
    clearInterval(this.#mailTimer);
    clearTimeout(this.#copyTimer);
    this.#waited.stop();
  }

  protected willUpdate(changed: Map<PropertyKey, unknown>): void {
    if (changed.has("route")) {
      // A new placement opens what its route names, written as the page writes it.
      const named = parseAddress(this.route);
      this.#placed = null;
      // A new placement opens with an empty box.
      this.#box?.close();
      this.#box = null;
      this.#setAt(named);
    }
  }

  /** After every change of the roster's feed: a value that is up is kept with its time, the
   * mail state is read again when the waiting mail or the bound names changed, and
   * launcher's running launches and sessions' headers on every new value. */
  #rosterRead(): void {
    const feed = this.#feed;
    if (feed === null) return;
    const value = feed.value;
    const now = feed.now();
    if (value !== null && value !== this.#taken) {
      this.#taken = value;
      this.#today = newestDay(this.#today, value.today);
      void this.#readRunning();
      void this.#readTurns();
      if (value.state === "up" && now !== null) {
        this.#kept = { value, at: now };
        const key = mailKey(value);
        if (this.#mailKey !== null && key !== this.#mailKey) this.#readMail();
        this.#mailKey = key;
        this.#readSessions();
      }
    }
    this.requestUpdate();
  }

  // -- acts --------------------------------------------------------------------------------

  /** Opens `address`, closing what was open. */
  open(address: Address): void {
    if (sameAddress(address, this.#at)) return;
    this.#placed = null;
    this.#details = false;
    this.#setAt(address);
    this.requestUpdate();
  }

  /** Opens `address` and writes it as the browser's address. A route the page can't read
   * is left as it is: rewritten, the shell's next modules event would place the page
   * again at the new route, and the line that says so would go. */
  #setAt(address: Address): void {
    this.#at = address;
    if (address.piece === "unknown") return;
    const path = addressWrite(address, location.pathname);
    if (path !== null) history.replaceState(history.state, "", path);
  }

  #toggle(item: FrameRow): void {
    this.open(item.open ? NOTHING_OPEN : { piece: "agent", qualified: item.row.lead });
  }

  #act(act: Act): void {
    this.#focusBox = act.kind === "reply" || act.kind === "message";
    if (act.kind === "reply") this.open({ piece: "reply", message_id: act.message_id });
    else if (act.kind === "message") this.open({ piece: "agent", qualified: act.to });
  }

  /** Puts `text` on the clipboard; the act named `what` then reads `Copied` for a while. */
  async #copy(what: string, text: string): Promise<void> {
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      return;
    }
    this.#copied = what;
    clearTimeout(this.#copyTimer);
    this.#copyTimer = setTimeout(() => {
      this.#copied = null;
      this.requestUpdate();
    }, COPIED_MS);
    this.requestUpdate();
  }

  /** `Launch` on a closed row: Home's box on `name`, ready to launch, or on the seat whose
   * comms name it is. */
  #launch(name: string) {
    const route = launchRoute(name);
    return html`<a class="do moxi-button moxi-small" href=${`/m/ui/${route}`} data-action="launch" @click=${(event: MouseEvent) => {
      if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      navigate("ui", route);
    }}>${ACT_WORDS.launch}</a>`;
  }

  #link(module: string, route: string, text: string, extra: { cls?: string; action: string }) {
    return html`<a class=${ifDefined(extra.cls)} href=${`/m/${module}/${route}`} data-action=${extra.action}
      @click=${(event: MouseEvent) => {
        if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        navigate(module, route);
      }}>${text}</a>`;
  }

  // -- drawing -----------------------------------------------------------------------------

  /** The frame now; the address's placement is kept once its reads have answered. */
  protected frame(): Frame | null {
    const feed = this.#feed;
    const mail = this.#mail;
    if (feed === null || mail === null) return null;
    const frame = frameModel({
      roster: feed, kept: this.#kept, mail, now: feed.now(), today: this.#today, hasCache: installed("cache"),
      hasLauncher: installed("launcher"), opensBox: installed("launcher") && !gateway(), waitedMs: this.#waited.waitedMs(), at: this.#at, placed: this.#placed,
      launched: installed("launcher") ? joinRunning(this.#running, this.#kept?.value.rows ?? [], this.#when) : null,
      runningLine: installed("launcher") ? this.#runningLine : null,
      // The box that sent keeps its row, and so its answer, until the next act in it.
      keep: this.#box !== null && this.#box.lineFrom === "send" ? this.#box.to : null,
      messagesRead: this.#messages !== null && !this.#messages.loading,
      authorOf: (id) => authorIn([this.#todayRead, ...this.#days], id),
    }, times);
    this.#placed = frame.placed;
    return frame;
  }

  render() {
    const frame = this.frame();
    const opened = frame?.opened;
    // The box and the queue follow an opened agent row's address or an opened other name;
    // `All mail with` opens its row with neither.
    this.#drawnTo = opened?.kind === "agent" ? frame?.rows.find((item) => item.open)?.to ?? null
      : opened?.kind === "other" ? opened.qualified : null;
    this.#drawnReply = opened?.kind === "agent" ? opened.reply : null;
    this.#drawnSession = null;
    this.#leadsWanted = frame !== null && wantsLeads(frame.others);
    this.#drawnThread = opened?.kind === "thread" ? { a: opened.a, b: opened.b }
      : opened?.kind === "mail" ? { a: opened.qualified, b: null } : null;
    if (frame === null || frame.state === "gone") return nothing;
    if (frame.state === "loading") {
      return html`<div class="moxi-page">${this.#header(null)}${frame.reading !== null
        ? html`<p class="waiting" data-line="reading" role="status">${frame.reading}</p>` : nothing}${this.#lines(frame)}</div>`;
    }
    const others = frame.others.length > 0 && !frame.stale;
    return html`<div class="moxi-page">
      ${this.#header(frame)}
      ${frame.down !== null ? this.#down(frame.down) : nothing}
      ${frame.lastRead !== null ? html`<p class="note" data-line="last-read">${frame.lastRead}</p>` : nothing}
      ${frame.label !== null || others ? html`<div class=${frame.stale ? "stale" : ""} data-part="agents">
        ${frame.label !== null ? this.#agents(frame) : nothing}${others ? this.#others(frame) : nothing}</div>` : nothing}
      ${frame.empty !== null ? this.#empty(frame.empty) : nothing}
      ${this.#noticesPart(frame.stale)}
      ${this.#messagesPart(frame.stale)}
      <div class="cfoot" data-part="foot"><span data-line="answering">${frame.foot ?? ""}</span>${
        this.#link("ui", SETTINGS_ROUTE, SETTINGS_LINK, { action: "settings" })}</div>
      ${this.#lines(frame)}</div>`;
  }

  /** The title, and the roster's counts once a roster is drawn. */
  #header(frame: Frame | null) {
    const counts = frame !== null && frame.label !== null ? countsOf(frame.rows.map((item) => item.row)) : [];
    return html`<header class="moxi-header"><div><h1 class="moxi-title">Comms</h1>${counts.length > 0
      ? html`<p class="moxi-summary" data-line="summary">${counts.map((count, at) =>
        html`${at > 0 ? " · " : ""}<b>${count.n}</b> ${count.words}`)}</p>` : nothing}</div></header>`;
  }

  /** The agents: one boxed table, a row a name, with a mark before each state. */
  #agents(frame: Frame) {
    const mail = frame.opened.kind === "mail";
    return html`<section class="moxi-section" data-group="agents" aria-labelledby="agents-head">
      <div class="moxi-section-head"><h2 id="agents-head"><moxi-ui-icon name="mail"></moxi-ui-icon>Agents</h2><span
        class="moxi-chip moxi-count" data-line="label">${frame.label}</span></div>
      <div class="moxi-box"><div class="moxi-table agents" role="table" aria-labelledby="agents-head">
        <div class="moxi-labels" role="row"><div role="columnheader">Name</div><div role="columnheader">State</div><div
          role="columnheader" class="c-where">Where</div><div role="columnheader">Mail and cache</div><div
          role="columnheader"><span class="moxi-visually-hidden">Acts</span></div><div role="columnheader"><span
          class="moxi-visually-hidden">Open</span></div></div>
        ${repeat(frame.rows, (item) => item.row.name, (item) => this.#row(item, frame.stale, mail))}
      </div></div></section>`;
  }

  #lines(frame: Frame) {
    const read = this.#messages;
    const failed = read === null ? null : readLine("The messages", read);
    const noticesFailed = this.#notices === null ? null : readLine("The expiry notices", this.#notices);
    const lines = [...frame.lines, ...(failed !== null ? [{ key: "messages", text: failed }] : []),
                   ...(noticesFailed !== null ? [{ key: "notices", text: noticesFailed }] : []),
                   ...(this.#showFailed !== null ? [{ key: "show", text: this.#showFailed }] : []),
                   ...(this.#rereadFailed !== null ? [{ key: "reread", text: this.#rereadFailed }] : [])];
    return lines.map((line) => html`<p class="last" data-line=${`foot-${line.key}`} role="status">${line.text}</p>`);
  }

  /** The durable owner obligations for message copies that expired undelivered. */
  #noticesPart(stale: boolean) {
    const notices = this.#notices?.value?.notices ?? [];
    if (notices.length === 0) return nothing;
    return html`<section class=${stale ? "moxi-section stale" : "moxi-section"} data-part="notices"
        data-group="expiry-notices" aria-labelledby="notices-head">
      <div class="moxi-section-head"><h2 id="notices-head"><moxi-ui-icon name="time"></moxi-ui-icon>Expiry notices</h2><span
        class="moxi-chip moxi-count">${notices.length}</span></div>
      <div class="notices">${repeat(noticeGroups(notices, times), (group) => group.kind, (group) => html`<moxi-ui-notice
        kind=${group.kind} data-kind=${group.kind} summary=${group.summary} cause=${group.cause} more=${group.more}><ul
        slot="detail">${group.lines.map((line) => html`<li data-key=${line.key}>${line.text}</li>`)}</ul></moxi-ui-notice>`)}</div>
    </section>`;
  }

  // -- messages ----------------------------------------------------------------------------

  /** `Today`, `Earlier today`, the days added and `Before today`; dim with no acts while the
   * roster isn't up. */
  /** The addresses that are the operator: the server's mark, and the authors of the
   * operator's messages the page holds. */
  #him(): Set<string> {
    return new Set(["operator", ...operatorAddresses(this.#mail?.value ?? null),
                    ...[this.#todayRead, ...this.#days].flatMap((read) =>
                      (read?.messages ?? []).filter(byHim).map((message) => message.author))]);
  }

  #messagesPart(stale: boolean) {
    const rows = this.#kept?.value.rows ?? [];
    const him = this.#him();
    // The thread opens under the newest message row between its two addresses.
    const drawn = this.#drawnThread;
    const pair = stale || drawn === null || drawn.b === null ? null : { a: drawn.a, b: drawn.b };
    const thread = pair !== null && this.#thread !== null && this.#messages !== null && !this.#messages.loading
      ? this.#thread : null;
    const anchor = thread === null || pair === null ? null
      : [this.#todayRead, ...this.#days].flatMap((read) => read?.messages ?? [])
        .find((message) => between(message, pair.a, pair.b, him))?.message_id ?? null;
    const view = messagesView(this.#todayRead, this.#days, {
      bound: (qualified) => rows.some((row) => row.qualified === qualified && row.live), hasCache: installed("cache"),
      him: (tag) => him.has(tag),
    }, this.#when, this.#today, times);
    if (view.groups.length === 0 && view.before === null && thread === null) return nothing;
    const show = (key: string, read: () => Promise<void>) => html`<button type="button" data-action=${key}
      ?disabled=${stale || this.#showing !== null} @click=${() => void this.#show(key, read)}>${SHOW}</button>`;
    return html`<section class="moxi-section" aria-labelledby="messages-head"><div class="moxi-section-head"><h2
      id="messages-head"><moxi-ui-icon name="mail"></moxi-ui-icon>Messages</h2></div><div class="moxi-box"><div
      class=${stale ? "grps msgs stale" : "grps msgs"} data-part="messages">
      ${thread !== null && anchor === null ? html`<section class="grp" data-group="thread"><div class="gk">${THREAD_LABEL}</div>
        <div class="gl">${this.#threadPart(thread, him)}</div></section>` : nothing}
      ${view.groups.map((group) => html`<section class="grp" data-group=${group.key}><div class="gk">${group.label}</div>
        <div class="gl">${repeat(group.rows, (row) => row.message_id, (row) => html`<moxi-ui-row data-message=${
          row.message_id} name=${row.name} where=${ifDefined(row.where || undefined)} fact=${row.time} lead=${row.text}
          ?open=${thread !== null && row.message_id === anchor}>${thread !== null && row.message_id === anchor
          ? html`<button type="button" slot="acts" class="do" data-action="close-thread" aria-expanded="true"
            @click=${() => this.open(NOTHING_OPEN)}>${CLOSE}</button>${this.#threadPart(thread, him)}`
          : !stale && row.thread !== null ? html`<button type="button" slot="acts" class="do" data-action="open-thread"
            @click=${() => this.open(threadAddress(row.thread?.a ?? "", row.thread?.b ?? ""))}>${OPEN}</button>` : nothing}
          </moxi-ui-row>`)}${group.show !== null && group.key !== "today" ? html`<div class="one" data-line="more"><span>${
          group.more}</span>${show(`more:${group.key}`, () => this.#readMore(group.show?.day ?? null,
                                                                              group.show?.before ?? ""))}</div>` : nothing}
        </div></section>${group.key === "today" && group.show !== null ? html`<section class="grp" data-group="earlier-today">
          <div class="gk">${EARLIER_TODAY}</div><div class="gl"><div class="one" data-line="more"><span>${group.more}</span>${
          show("more:today", () => this.#readMore(null, group.show?.before ?? ""))}</div></div></section>` : nothing}`)}
      ${view.before !== null ? html`<section class="grp" data-group="before"><div class="gk">${view.before.label}</div>
        <div class="gl"><div class="one" data-line="before"><span>${view.before.text}</span>${show("before", () =>
          this.#readDay(view.before?.earlier.day ?? "", view.before?.earlier.before ?? ""))}</div></div></section>`
        : nothing}
    </div></div></section>`;
  }

  /** An opened thread: its header, `Show earlier`, its messages oldest first, each cut at
   * four lines with `Show all`, and its foot; `Reading…` while its first read is out. */
  #threadPart(reads: ThreadReads, him: ReadonlySet<string>) {
    const held = reads.held;
    const failed = reads.failure !== null
      ? html`<p class="note" data-line="thread-failed" role="status">The thread can't be read: ${
        reads.failure.replace(/\.$/, "")}.</p>` : nothing;
    if (held === null) {
      return html`<div class="det thr" data-part="thread">${reads.loading
        ? html`<p class="note" data-line="reading" role="status">${READING}</p>` : nothing}${failed}</div>`;
    }
    const view = threadView(held, {
      a: reads.a, b: reads.b, roster: this.#kept?.value.rows ?? [], him,
      owedBy: (this.#mail?.value?.owed ?? []).map((entry) => entry.author), hasCache: installed("cache"), when: this.#when,
    });
    const earlier = view.earlier;
    const lastId = view.lastId;
    return html`<div class="det thr" data-part="thread" data-a=${reads.a} data-b=${reads.b ?? ""}>
      <p class="cap" data-line="thread-header">${view.header}</p>
      ${earlier !== null ? html`<p class="day" data-line="show-earlier"><button type="button" data-action="show-earlier"
        ?disabled=${reads.showing} @click=${() => void reads.showEarlier()}>${SHOW_EARLIER}</button> · ${earlier.text}</p>`
        : nothing}
      ${repeat(view.messages, (one) => one.message_id, (one) => {
        const key = `thread:${one.message_id}`;
        return html`<div class="tm" data-message=${one.message_id}><p class="h">${one.author} <span class="d">${one.rest
          }</span></p><p class=${this.#whole.has(key) ? "msg" : "msg cut"} data-message=${key}>${one.text}</p>${
          this.#cut.has(key) && !this.#whole.has(key) ? html`<button type="button" class="d" data-action="show-all"
            @click=${() => { this.#whole.add(key); this.requestUpdate(); }}>${SHOW_ALL}</button>` : nothing}</div>`;
      })}
      <div class="foot flush">${view.write.map((side) => html`<button type="button" data-action="message-side"
        data-address=${side} @click=${() => {
          this.#focusBox = true;
          this.open({ piece: "agent", qualified: side });
        }}>${ACT_WORDS.message} ${side}</button>`)}${lastId !== null ? html`<button type="button" class="d"
        data-action="copy-last-id" @click=${() => void this.#copy("last-id", lastId)}>${
        this.#copied === "last-id" ? COPIED : COPY_LAST_ID}</button>` : nothing}</div>
      ${failed}
    </div>`;
  }

  /** Runs one `Show`'s read; one at a time. */
  async #show(key: string, read: () => Promise<void>): Promise<void> {
    if (this.#showing !== null) return;
    this.#showing = key;
    this.#showFailed = null;
    this.requestUpdate();
    try {
      await read();
    } finally {
      this.#showing = null;
      this.requestUpdate();
    }
  }

  /** One read of `/api/messages` for a `Show`; null after it failed, with its line set. */
  async #page(path: string): Promise<Messages | null> {
    const result = await api("comms", path);
    const value = result.status === 200 ? parseMessagesAnswer(result.data) : null;
    if (value === null || value.state !== "up") {
      const why = value?.detail ?? failureWhy(result.status);
      this.#showFailed = `The messages can't be read: ${why.replace(/\.$/, "")}.`;
      return null;
    }
    return value;
  }

  /** `Earlier today · Show`, or a day's own `Show`: thirty more of that day below `before`. */
  async #readMore(day: string | null, before: string): Promise<void> {
    const value = await this.#page(messagesPath({ day, before, limit: MORE }));
    if (value === null) return;
    if (day === null) {
      const held = this.#todayRead;
      if (held !== null) this.#todayRead = { ...held, messages: joined(held.messages, value.messages), more: value.more };
      return;
    }
    this.#days = this.#days.map((read) => (read.day !== day ? read
      : { ...read, messages: joined(read.messages, value.messages), more: value.more }));
  }

  /** `Before today · Show`: the newest day before what the page shows, under its own label. */
  async #readDay(day: string, before: string): Promise<void> {
    const value = await this.#page(messagesPath({ day, before, limit: MORE }));
    if (value === null) return;
    this.#days = [...this.#days, { day, messages: value.messages, more: value.more, earlier: value.earlier,
                                   cursor: before }];
  }

  #down(down: Down) {
    const copy = down.copy;
    return html`<div class="moxi-box" data-part="down"><div class="grps"><section class="grp"><div class="gk">${DOWN_LABEL}</div><div class="gl">
      <div class="down"><div class="l1" data-line="down">${down.what}</div>${down.line !== null
        ? html`<div class="l2"><span>${copy !== null ? html`<code>${copy}</code>` : nothing}${down.line}</span>${copy !== null
          ? html`<button type="button" data-action="copy-doctor" @click=${() => void this.#copy("doctor", copy)}>${
            this.#copied === "doctor" ? COPIED : COPY}</button>` : nothing}</div>` : nothing}</div>
    </div></section></div></div>`;
  }

  #empty(empty: Empty) {
    const command = empty.command;
    return html`<div class="moxi-box"><div class="quietline" data-line="empty">${empty.line}</div>
      <div class="first" data-part="empty"><p>${empty.sentence}</p>
        ${empty.offersLaunch ? html`<p>${this.#link("ui", "", LAUNCH_FROM_HOME, { cls: "x", action: "launch-home" })}</p>` : nothing}
        ${command !== null ? html`<p><code>${command}</code> <button type="button" class="x" data-action="copy-command"
          @click=${() => void this.#copy("command", command)}>${this.#copied === "command" ? COPIED : COPY}</button></p>`
          : nothing}</div></div>`;
  }

  /** `Other names · <names> · Show`; shown, one row each, with `Message` on those that take
   * mail, and the box under the one opened. */
  #others(frame: Frame) {
    const opened = frame.opened;
    if (opened.kind !== "others" && opened.kind !== "other") {
      return html`<div class="moxi-box others"><div class="grps"><section class="grp" data-group="others"><div
        class="gk">${OTHER_NAMES}</div><div class="gl"><div class="one" data-line="others"><span class="cut">${
        otherNamesWords(frame.others)}</span><button type="button" data-action="show-others"
        @click=${() => this.open({ piece: "others" })}>${SHOW}</button></div></div></section></div></div>`;
    }
    const at = opened.kind === "other" ? opened.qualified : null;
    const row = (other: OtherName) => {
      const open = other.qualified === at;
      return html`<moxi-ui-row data-name=${other.qualified} name=${other.qualified}
          where=${ifDefined(otherWhere(other) ?? undefined)}
          lead=${ifDefined(installed("projects") ? leadsWords(other, this.#leads) ?? undefined : undefined)} ?open=${open}>${open
        ? html`<button type="button" slot="acts" class="do" data-action="close" aria-expanded="true"
          @click=${() => this.open({ piece: "others" })}>${CLOSE}</button><div class="det" data-part="opened"
          data-to=${other.qualified}>${this.box(null, other.qualified)}</div>`
        : other.writable ? html`<button type="button" slot="acts" class="do" data-action="message" @click=${() =>
          this.#act({ kind: "message", to: other.qualified })}>${ACT_WORDS.message}</button>` : nothing}</moxi-ui-row>`;
    };
    return html`<div class="moxi-box others"><div class="grps"><section class="grp" data-group="others"><div
      class="gk">${OTHER_NAMES}</div><div class="gl">${repeat(frame.others, (other) => other.qualified, row)}</div></section>
    </div></div>`;
  }

  // A row of the agents' table. Its words also stay on the row's own attributes (`where`,
  // `fact`, `lead`, `lead-more` and their weights), which the table form draws nothing of, so what the page
  // worked out for a row can be read off the row itself.
  #row(item: FrameRow, stale: boolean, mail: boolean) {
    const { row } = item;
    const toggle = (): void => this.#toggle(item);
    const where = row.where ?? this.#sessionWhere(row.addresses.find((one) => one.qualified === row.lead)?.row ?? null);
    const mark = markOf(row);
    const acts = stale ? [] : item.open
      ? this.#drawnReply !== null && item.to !== null ? [html`<button type="button" class="do moxi-button moxi-small"
          data-action="message" @click=${() => this.#act({ kind: "message", to: item.to as string })}>${ACT_WORDS.message
          }</button>`] : []
      : row.acts.map((act) => act.kind === "launch" ? this.#launch(row.name)
        : html`<button type="button" class="do moxi-button moxi-small" data-action=${act.kind}
          @click=${() => this.#act(act)}>${ACT_WORDS[act.kind]}</button>`);
    return html`<moxi-ui-row layout="table" ?toggles=${!stale} data-name=${row.name} name=${row.name}
        where=${ifDefined(where ?? undefined)} fact=${ifDefined(row.fact?.text)} ?fact-heavy=${row.fact?.heavy ?? false}
        lead=${row.line.lead} ?lead-heavy=${row.line.heavy} lead-more=${ifDefined(row.line.more ?? undefined)} note=${ifDefined(item.note ?? undefined)} ?open=${item.open}
        @moxi-row-toggle=${toggle}>
      <div slot="cell" role="cell" class="c-name"><span class=${mark.need ? "moxi-need" : ""}>${row.name}</span></div>
      <div slot="cell" role="cell" class="c-state" data-label="State"><span class="moxi-state"><moxi-ui-mark plain
        state=${mark.state}></moxi-ui-mark><span class=${mark.need || row.line.heavy ? "moxi-need" : ""}>${row.line.lead
        }</span></span>${row.line.more !== null ? html` <span class="more">· ${row.line.more}</span>` : nothing}</div>
      <div slot="cell" role="cell" class="c-where" data-label="Where">${where ?? ""}</div>
      <div slot="cell" role="cell" class="c-fact" data-label="Mail and cache"><span class=${row.fact?.heavy
        ? "moxi-need" : ""}>${row.fact?.text ?? ""}</span></div>
      <div slot="cell" role="cell" class="c-acts">${acts}</div>
      ${item.open && item.to !== null ? mail ? this.#mailPart() : this.opened(item, item.to) : nothing}
    </moxi-ui-row>`;
  }

  /** `All mail with <address>`, opened under its row: every message by or to it, as a
   * thread. */
  #mailPart() {
    const thread = this.#thread;
    return thread !== null && thread.b === null ? this.#threadPart(thread, this.#him()) : nothing;
  }

  /** What an opened agent row shows under its lines, speaking for the address `to`: the
   * addresses it can speak for, `Cache`, the queue in full, `Waits on`, `Directs`,
   * `Directed by`, the send box, then `Details`. */
  protected opened(item: FrameRow, to: string): unknown {
    const feed = this.#feed;
    const now = feed?.now() ?? null;
    if (feed === null || now === null) return nothing;
    const roster = this.#kept?.value.rows ?? [];
    const queue = this.#queueFor === to && this.#queue !== null ? this.#queue
      : { loading: true, gone: false, failure: null, value: null };
    const live = item.row.addresses.find((one) => one.qualified === to)?.row ?? null;
    this.#drawnSession = installed("sessions") && live !== null ? sessionOf(live) : null;
    const drawn = this.#drawnSession;
    const sessionOut = (installed("launcher") && !this.#runningAnswered)
      || (drawn !== null && !this.#sessionsAnswered.has(keyOf(drawn)));
    const view = openedAgent({
      row: item.row, to, roster, asks: this.#mail?.value?.asks ?? [], queue, now,
      when: (at) => whenWords(at, this.#today, times), hasCache: installed("cache"), hasSessions: installed("sessions"),
      session: installed("sessions") ? sessionLine(headerOf(this.#sessionReads, live), this.#today, times) : null,
      sessionOut, showsDetails: this.#details,
    });
    const sessionId = view.sessionId;
    return html`<div class="det" data-part="opened" data-to=${to}>
      ${view.choices.length > 0 ? html`<div class="r" data-line="address"><span class="k">Address</span><span class="f">${
        view.choices.map((choice) => html`<button type="button" class="pick" aria-pressed=${choice.current ? "true" : "false"}
          data-action="address" data-address=${choice.qualified}
          @click=${() => this.open({ piece: "agent", qualified: choice.qualified })}>${choice.qualified}</button>`)}</span>
        <span></span></div>` : nothing}
      ${view.before.map((line) => this.#line(line))}
      ${view.queue.map((group) => group.items.map((one, i) => html`<div class="r" data-line=${group.label.toLowerCase()}
        data-message=${one.message_id}><span class="k">${i === 0 ? group.label : ""}</span><span class="f"><span
        class=${this.#whole.has(one.message_id) ? "msg" : "msg cut"} data-message=${one.message_id}>${one.time} from ${
        one.author} · ${one.text}</span>${this.#cut.has(one.message_id) && !this.#whole.has(one.message_id)
          ? html` <button type="button" class="d" data-action="show-all" @click=${() => {
            this.#whole.add(one.message_id);
            this.requestUpdate();
          }}>${SHOW_ALL}</button>` : nothing}</span>${this.queueAct(one, to)}</div>`))}
      ${view.more !== null ? html`<p class="note" data-line="more">${view.more}</p>` : nothing}
      ${view.queueNote !== null ? html`<p class="note" data-line="queue-note">${view.queueNote}</p>` : nothing}
      ${this.#box?.to === to ? saidLine(this.#box.view({ when: this.#when }).taken, "taken") : nothing}
      ${view.after.map((line) => this.#line(line))}
      ${this.box(item, to)}
      <div class="foot"><button type="button" class="d" data-action="all-mail"
        @click=${() => this.open({ piece: "mail", qualified: to })}>${ALL_MAIL_WITH} ${to}</button><button type="button"
        class="d" data-action="details" aria-expanded=${this.#details ? "true" : "false"}
        @click=${() => { this.#details = !this.#details; this.requestUpdate(); }}>${DETAILS}</button></div>
      ${view.details !== null ? html`${view.details.map((line) => this.#line(line))}${sessionId !== null
        ? html`<div class="foot"><button type="button" class="d" data-action="copy-id"
          @click=${() => void this.#copy("id", sessionId)}>${this.#copied === "id" ? COPIED : COPY_ID}</button></div>`
        : nothing}<p class="help" data-line="help">${HELP}</p>` : nothing}
    </div>`;
  }

  /** The act at the right of one queued message: `Take back` on the operator's own while the
   * books can still take it back. */
  protected queueAct(item: { message_id: string; takeable: boolean }, to: string): unknown {
    const box = this.#box;
    if (!item.takeable || box === null || box.to !== to) return html`<span></span>`;
    return html`<button type="button" class="x" data-action="take-back" ?disabled=${box.taking.has(item.message_id)}
      @click=${() => void box.takeBack(item.message_id)}>${TAKE_BACK}</button>`;
  }

  #when = (at: number): string => whenWords(at, this.#today, times);

  /** sessions' where for a row's lead, where launcher gives none: null without sessions. */
  #sessionWhere(lead: RosterRow | null): string | null {
    return installed("sessions") ? sessionWhere(headerOf(this.#sessionReads, lead), this.#today, times) : null;
  }

  /** The send box of an opened row, written to `to`, and the line under it: comms' `send`
   * block, drawing this page's box. */
  protected box(_item: FrameRow | null, to: string): unknown {
    const box = this.#box;
    if (box === null || box.to !== to) return nothing;
    const queue = this.#queueFor === to ? this.#queue?.value ?? null : null;
    const view = box.view({ when: this.#when, queue,
                            working: workingIn(this.#kept?.value.rows ?? [], this.#openTurns) });
    return html`<moxi-comms-send to=${to} .box=${box} .view=${view} .queue=${queue}></moxi-comms-send>`;
  }

  /** After Send or `Take back` answered: the mail and the queue are read again. A reply that
   * was sent leaves the box answering nothing, and the address says the row alone. */
  #acted(box: SendBox): void {
    if (this.#box !== box) return;
    const placed = this.#placed;
    if (box.reply === null && placed !== null && placed.opened.kind === "agent" && placed.opened.reply !== null) {
      this.#placed = { opened: { ...placed.opened, reply: null }, line: null };
      this.#boxReplyId = null;
      this.#setAt({ piece: "agent", qualified: box.to });
    }
    this.#readMail();
    this.requestUpdate();
  }

  #line(line: Line) {
    const link = line.link;
    let end: unknown = html`<span></span>`;
    if (link?.kind === "cache") end = this.#link("cache", "", line.label, { cls: "x", action: "cache" });
    else if (link?.kind === "sessions") end = this.#link("sessions", link.route, SESSIONS_LINK, { cls: "x", action: "sessions" });
    else if (link?.kind === "thread") {
      end = html`<button type="button" class="x" data-action="thread"
        @click=${() => this.open(threadAddress(link.a, link.b))}>${THREAD_LINK}</button>`;
    }
    return html`<div class="r" data-line=${line.key}><span class="k">${line.label}</span><span class="f">${line.value}${
      line.tail !== null ? html` <span class="d">· ${line.tail}</span>` : nothing}</span>${end}</div>`;
  }

  /** Reads projects once an idle name first shows in `Other names`, follows the opened row's
   * address with a read of its queue, asks sessions again for its session once each time a
   * row is opened, and marks the messages a four-line cut hides part of. */
  protected updated(changed: Map<PropertyKey, unknown>): void {
    super.updated(changed);
    if (!this.#leadsWanted) this.#leadsAsked = false;
    else if (!this.#leadsAsked) {
      this.#leadsAsked = true;
      void this.#readLeads();
    }
    const session = this.#drawnSession;
    if ((session === null ? null : keyOf(session)) !== this.#sessionFor) {
      this.#sessionFor = session === null ? null : keyOf(session);
      if (session !== null) this.#rereadSession(session);
    }
    const to = this.#drawnTo;
    if (to !== this.#queueFor) {
      this.#queue?.close();
      this.#queueFor = to;
      this.#cut.clear();
      this.#whole.clear();
      this.#queue = to === null ? null
        : new Feed<Queue>(() => api("comms", `api/queue?name=${encodeURIComponent(to)}`), parseQueue,
                          () => this.requestUpdate(), { clocked: false });
      void this.#queue?.refresh();
    }
    const pair = this.#drawnThread;
    if (pair?.a !== this.#thread?.a || pair?.b !== this.#thread?.b) {
      this.#thread?.close();
      this.#thread = pair === null ? null : new ThreadReads(pair.a, pair.b, {
        get: (path) => api("comms", path),
        onChange: () => {
          this.#today = newestDay(this.#today, this.#thread?.today ?? null);
          this.requestUpdate();
        },
        newestKnown: () => this.#todayRead?.messages[0]?.message_id ?? null,
      });
      void this.#thread?.refresh();
      // Its `Reading…` shows while the first read is out.
      if (this.#thread !== null) this.requestUpdate();
    }
    if ((this.#box?.to ?? null) !== to) {
      this.#box?.close();
      const reply = this.#drawnReply;
      this.#boxReplyId = reply?.message_id ?? null;
      if (to === null) this.#box = null;
      else {
        const box: SendBox = new SendBox(to, reply, {
          post: (path, body) => {
            // Each check reads turns again, so the line says whether the recipient is working now.
            if (path === "api/check") void this.#readTurns();
            return api("comms", path, body);
          },
          onChange: () => this.requestUpdate(),
          onActed: () => this.#acted(box), now: () => this.#feed?.now() ?? Date.now() / 1000, hasCache: installed("cache"),
          offersTakeBack: true,
        });
        this.#box = box;
        void box.check();
      }
    } else if (this.#box !== null && (this.#drawnReply?.message_id ?? null) !== this.#boxReplyId) {
      this.#boxReplyId = this.#drawnReply?.message_id ?? null;
      this.#box.answer(this.#drawnReply);
    }
    if (this.#focusBox && this.#box !== null) {
      const sender = this.renderRoot.querySelector<CommsSend>(`moxi-comms-send[to="${CSS.escape(this.#box.to)}"]`);
      if (sender !== null) {
        this.#focusBox = false;
        void sender.updateComplete.then(() => sender.focusText());
      }
    }
    let grew = false;
    for (const node of this.renderRoot.querySelectorAll<HTMLElement>(".msg.cut")) {
      const id = node.dataset.message;
      if (id !== undefined && node.scrollHeight > node.clientHeight + 1 && !this.#cut.has(id)) {
        this.#cut.add(id);
        grew = true;
      }
    }
    if (grew) this.requestUpdate();
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, CommsPage);
