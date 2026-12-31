// <moxi-sessions-list>: the list of sessions, which sessions' page shows at its own
// address, drawn in the ui kit (`kitStyles`) inside its page column (`.moxi-page`). From
// top to bottom: the header, with the title `Sessions`, a summary of the counts (`3
// running · 1 working · 62 sessions`, each number in the text colour) and the header's
// acts at the right (turns' `Live sessions` and `Upload`); the toolbar, with the find field
// and the filters (`Folder`, or `Project` in its place with projects installed, `Harness`,
// `When`, each a bordered button with a menu, then `Clear` when one is set); then a section
// per group (`Running`, `Active recently`, a group per day, `No date`, `Earlier`), each a
// heading with its icon, a count chip and a dim note, over one box holding a table; then a
// dim line for each harness whose sessions were not all read. A list with no session draws
// its empty state (`<moxi-ui-empty>`) in the sections' place. A row names where it runs by
// the project that holds its folder where the row names one (`project`, which sessions'
// page server asks projects for), else by the folder.
//
// Each table has a label row and a `<moxi-ui-row layout="table">` per session with six
// cells: Session, Project, State (a plain mark and its words), Last message (the time
// alone), Cache and Harness (with the model of a running launch, which leaves it from 960
// to 1200 px of the box, where the opened row says it). Under 960 px of the box the
// Harness column goes, under 780 px the Project column, under 620 px the Cache column;
// at 720 px of window and under each row is a card that shows every cell again. A group's
// `N more`, a day's program line with its rows, and `Earlier`'s line are rows of one cell
// in the same table. A prompt match is a cell across the session row. A row's problem
// line is turns' trouble and comms' held mail.
//
// It places what the list's model (`list.ts`) returns and decides nothing about what is
// shown: a piece the model gives as null is not drawn, and every word comes from there.
// It makes the requests: `/api/list` when it opens, when its tab is shown again and every
// 30 seconds while the tab is visible; `/api/more` for a group's `Show`, a day's program
// line, `Earlier`, and for each read the model asks for after a newer list; `/api/folders`
// when the Folder or the Project menu opens. The find field sends its text 250 ms after
// the last key. A late prompt search gives the list one extra read after a second.
//
// A row that opens has the row's chevron, named `Open <name>`: it or a click on the row's
// line opens the row in place, and the list keeps which rows are open. A launched row's
// pin sits in the Session cell and does not open the row.
// An opened row shows, in the row's default slot, what the opened row's model
// (`opened.ts`) makes of the row's own message and `/api/session`: the route is read when
// the row is opened and not before, and again after a newer list only when that list
// shows the session changed. Several rows can be open at once. `Open` goes to the
// session's page, and `Copy` puts the harness's resume command on the clipboard. With
// launcher installed, at the desk, the row also asks launcher, when it is opened, whether
// it can resume the session (`running.ts`), and where it can, the foot links `Resume`,
// which opens Home's box on that session. Where it can't, nothing stands in its place.
//
// At its own address, `/m/sessions/`, the list keeps its state in the query of that
// address (`address.ts`): the filters, the find text as sent and how far each group was
// paged. It reads the address when it is placed, so Back from a transcript, a reload and
// a shared link bring the list back, and an address with a depth is read to that depth
// first (`restore.ts`). Its one writer rewrites the entry it is on after each change, and
// adds none. The rows opened in place and the scroll are kept in the history entry's own
// memory, which Back and a reload bring back and a link does not. What the address held
// that the list does not take is named in one dim line above the header. The list under
// an unknown route neither reads nor writes either.
//
// With launcher installed the list also reads launcher's `/api/running` with each read of
// the list, and at the desk follows launcher's topic `running`; the running group
// (`running.ts`, `list.ts`) is drawn first. A running row with a session opens in place as
// the list's rows do, and shows launcher's state of its session in its Harness cell
// (launcher's own `state` component, placed there where launcher offers it).
//
// A row a launch holds also carries ui's pin control in its Session cell (`pin.ts`): the
// launcher's kind `session`, keyed `<harness>/<session id>`, labelled with the name the
// row shows. It shows on hover and on focus. A running launch's row has it from
// `/api/running`. A row that is not running has it when `/api/sessions?limit=200&with_session=true`
// lists the session, paged with `before` only while a shown row is still unmatched and
// the last page was full. That read runs when the list first arrives, again when a later
// page of rows is shown and the log was not finished, and a second after launcher's
// topics `launches` and `sessions` change. The 30-second refresh does not read it again.
// A session started by hand has no control. Without the launcher, and through the gateway,
// the list places none and makes no read of the past sessions. `P` on a focused row is
// the shell's, for a `<moxi-ui-row>`; the list handles no key of its own.
//
// With comms installed, at the desk, the list also reads comms' `/api/roster` with each
// read of the list and follows comms' topic `roster`. A row whose session comms' live
// binding holds then says the mail waiting for that name, `1 held` (`switcher.ts`), on its
// problem line. A read that fails draws nothing of it.
//
// With turns installed, at the desk, the list refreshes the page's Turns snapshot with
// each read of the list. Each running row then says what
// turns says of its session (`live.ts`): its state word and what is busy, its trouble,
// and, opened, turns' `Now`, `Agents` and `Prompt box` lines; the summary counts the rows
// working. In every state of the list the header also links turns' page, worded with its
// title (`Live sessions`). The page's ask summaries let a waiting session lead its
// group with the request.
// The phone draws no live State details or link.
//
// With cache installed, at the desk, the list also reads cache's `/api/clocks` when it
// opens and when its tab is shown again, and follows cache's topic `clocks`. A row whose
// session has a clock record then says `warm until 19:12` or `cold` in its Cache cell,
// and, opened, has a `Cache` line linking cache's page (`clocks.ts`); on a running launch
// launcher's cache fact wins. The list is drawn again when a warm record's time comes, so
// the row turns cold then. A read that fails draws nothing of it. cache's routes are not
// the gateway's, so the phone reads none of it.
//
// At the desk the header's `Upload` opens the Upload panel (`upload.ts`) under the header,
// in every state of the list; the list reads again when an upload is done. The upload
// routes are not the gateway's, so the phone draws none.

import { css, html, LitElement, nothing } from "lit";
import { ifDefined } from "lit/directives/if-defined.js";
import { keyed } from "lit/directives/keyed.js";
import { live } from "lit/directives/live.js";
import { repeat } from "lit/directives/repeat.js";
import {
  api, components, gateway, installed, kitStyles, navigate, place, readLater, subscribe, times,
} from "/m/ui/client.js";

import { addressLine, LIST_PATH, memoryOf, readAddress, withMemory } from "./address.ts";
import type { WaitingAsk } from "./asks.ts";
import { Feed } from "./feed.ts";
import "./upload.ts";
import { UPLOAD } from "./upload-model.ts";
import { parseFolders, parseSession, readWithTyped } from "./list-feed.ts";
import type { FoldersAnswer, ListRow, SessionAnswer } from "./list-feed.ts";
import {
  CLEAR, columnsOf, filterLine, FIND_LABEL, FIND_WAIT_MS, folderMenu, foldersPath, FOUND, harnessMenu,
  listPath, listView, NARROW_FOLDERS, NARROW_PROJECTS, NO_FILTERS, OPEN_COLUMN, projectMenu, projectsPath, RANGE_FROM,
  RANGE_TO, REFRESH_MS, sessionPath, shownRow, statusLine, TITLE, toggleOpen, whenMenu, whenOf, YOU_TYPED,
} from "./list.ts";
import type {
  EmptyView, FilterKey, FilterLine, Filters, GroupView, LineView, MenuItem, RowView, RunningGroupView, RunningRowView,
  StatusLine, SummaryPart, When,
} from "./list.ts";
import { ListReader, mayWrite, SavedScroll, unreadOpened } from "./restore.ts";
import type { Act, Change } from "./restore.ts";
import { canResume, parseRunning, pastPath, RUNNING_PATH, RUNNING_TOPIC, runningKey, runningRead } from "./running.ts";
import {
  launchedPath, parseLaunched, PIN_KIND, PIN_PAGE_CAP, readAnother, runningPins, takePage,
} from "./pin.ts";
import type { PinWalk } from "./pin.ts";
import type { RunningEntry, RunningRead } from "./running.ts";
import { LABELS as LIVE_LABELS } from "./live.ts";
import type { LiveOpened, LiveRead } from "./live.ts";
import { CLOCKS_PATH, CLOCKS_TOPIC, clocksRead, clocksTopic, nextCold, serverNow } from "./clocks.ts";
import type { Clocks } from "./clocks.ts";

import { COPIED, COPIED_MS, openedView, readAgain } from "./opened.ts";
import { OLDER, OLDER_HELD, olderShown, olderView } from "./older.ts";
import { withOlder } from "./views.ts";
import type { OlderView } from "./older.ts";
import { heldOf } from "./switcher.ts";
import { ROSTER_PATH, ROSTER_TOPIC } from "./thread.ts";
import type { SaidView } from "./opened.ts";

const TAG = "moxi-sessions-list";
const readListRoute = (path: string) => readWithTyped((asked) => api("sessions", asked), path);

const STYLES = css`
  :host { display: block; min-width: 0; color: var(--moxi-text); font-family: var(--moxi-font-sans);
          font-size: var(--moxi-font-size); line-height: 20px; }
  * { box-sizing: border-box; }
  p { margin: 0; }
  button { font: inherit; color: inherit; background: none; border: 0; padding: 0; margin: 0; cursor: pointer;
           text-align: left; }
  a { color: inherit; text-decoration: none; }
  :focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: 2px; }
  .moxi-header-acts a, .moxi-header-acts button { white-space: nowrap; }

  .find { display: flex; align-items: center; gap: var(--moxi-space-2); flex: 1 1 320px; min-width: 0; max-width: 520px;
          height: 36px; padding: 0 var(--moxi-space-3); border: 1px solid var(--moxi-border-strong);
          border-radius: var(--moxi-radius); background: var(--moxi-bg-raised); color: var(--moxi-text-dim); }
  .find:focus-within { outline: 2px solid var(--moxi-accent); outline-offset: 1px; }
  .moxi-toolbar .find input { flex: 1 1 auto; height: auto; min-width: 0; padding: 0; border: 0; background: none;
                              outline: none; }
  .find input::placeholder { color: var(--moxi-text-dim); opacity: 1; }
  .find .x { flex: none; font-size: var(--moxi-font-size-sm); color: var(--moxi-text-dim); }
  .find .x:hover { color: var(--moxi-text); }

  .filters { display: flex; flex-wrap: wrap; align-items: center; gap: var(--moxi-space-2); min-width: 0; }
  .filters .f { display: inline-flex; align-items: center; gap: var(--moxi-space-2); }
  .filters .k { color: var(--moxi-text-dim); font-size: var(--moxi-font-size-sm); }
  .filters .moxi-button { min-height: 36px; color: var(--moxi-text-dim); }
  .filters .moxi-button.set { color: var(--moxi-text); }
  .filters .v { color: var(--moxi-text-dim); }
  .anchor { position: relative; display: inline-block; }
  /* The Folder and Project menus drop under their button; the other two open toward the
     left from their button's right edge. */
  .anchor[data-filter="harness"] .menu, .anchor[data-filter="when"] .menu { left: auto; right: 0; width: 280px; }
  .menu { position: absolute; z-index: 2; left: 0; top: calc(100% + 8px); width: 400px; max-height: 420px; overflow-y: auto;
          background: var(--moxi-bg); border: 1px solid var(--moxi-border-strong); border-radius: var(--moxi-radius-lg);
          padding: 6px 0; color: var(--moxi-text); white-space: normal; }
  .menu hr { border: 0; border-top: 1px solid var(--moxi-border); margin: 6px 0; }
  .menu .mi { display: grid; grid-template-columns: 20px fit-content(70%) minmax(0, 1fr) auto; align-items: baseline;
              width: 100%; padding: 7px 14px; }
  .menu .mi:hover { background: var(--moxi-bg-hover); }
  .menu .l, .menu .d { min-width: 0; overflow-wrap: anywhere; }
  .menu .d { color: var(--moxi-text-dim); padding-left: 10px; }
  .menu .t { color: var(--moxi-text-dim); font-variant-numeric: tabular-nums; padding-left: 10px; white-space: nowrap; }
  .menu .narrow { display: block; width: 100%; height: auto; font: inherit; color: var(--moxi-text); background: none; border: 0;
                  border-bottom: 1px solid var(--moxi-border); padding: 11px 14px 10px; margin: -6px 0 6px; outline: none; }
  .menu .narrow::placeholder { color: var(--moxi-text-dim); opacity: 1; }
  .menu .say { color: var(--moxi-text-dim); padding: 7px 14px 7px 34px; }
  .menu .range { display: flex; flex-wrap: wrap; gap: 8px 14px; padding: 7px 14px 7px 34px; color: var(--moxi-text-dim); }
  .menu .range label { display: inline-flex; align-items: baseline; gap: 8px; }
  .menu .range input { font: inherit; color: var(--moxi-text); background: var(--moxi-bg); border: 1px solid var(--moxi-border);
                       border-radius: var(--moxi-radius); padding: 2px 6px; min-width: 0; height: auto; }

  .status { margin-bottom: var(--moxi-space-4); overflow-wrap: anywhere; }
  .status.dim { color: var(--moxi-text-dim); }
  moxi-sessions-upload { display: block; margin-bottom: var(--moxi-space-5); }

  .s-table { --moxi-row-columns: minmax(0, 2.4fr) minmax(0, 1fr) minmax(0, 2.7fr) minmax(0, 1.3fr) minmax(0, 1.1fr)
             minmax(0, 1.2fr); }
  .s-table [slot="cell"] { overflow-wrap: anywhere; }
  .s-table .typed-match { grid-column: 1 / -1; order: 1; padding-top: 0; font-size: var(--moxi-font-size-sm); }
  .typed-match b { color: var(--moxi-text); }
  .c-time { font-variant-numeric: tabular-nums; }
  /* The pin sits over the name's end. It is out of the flow, so the row does not grow
     and no column moves when it shows. */
  moxi-ui-row:hover, moxi-ui-row:focus-within { --moxi-pin-shown: 1; }
  .c-session:has(moxi-ui-pin) { position: relative; }
  .c-session moxi-ui-pin { position: absolute; z-index: 1; right: 12px; top: 50%; transform: translateY(-50%); }
  .c-state .moxi-state { display: inline; }
  .c-state moxi-ui-mark { margin-right: 6px; vertical-align: 1px; }
  .c-state .more, .c-harness .model { color: var(--moxi-text-faint); }
  .c-state .more { display: block; font-size: var(--moxi-font-size-sm); }
  .c-state:has(moxi-ui-mark[state="yours"]) .more { color: var(--moxi-text-dim); }
  .c-harness [data-part="state"] { display: inline-block; margin-left: var(--moxi-space-2); vertical-align: middle; }
  .s-title { display: inline-flex; align-items: flex-end; gap: var(--moxi-space-3); min-width: 0; }
  .s-title .moxi-count { flex: none; margin-bottom: -1px; }
  .s-line { display: flex; flex-wrap: wrap; align-items: center; gap: var(--moxi-space-2) var(--moxi-space-3);
            min-height: 34px; padding: var(--moxi-space-1) var(--moxi-space-3); color: var(--moxi-text-dim);
            font-size: var(--moxi-font-size-sm); overflow-wrap: anywhere; }
  .s-table > .s-line:not(:last-child) { border-bottom: 1px solid var(--moxi-border); }
  .s-table > moxi-ui-row:has(+ .s-line) { border-bottom: 1px solid var(--moxi-border); }
  .s-line > [role="cell"] { display: flex; flex-wrap: wrap; align-items: center; gap: var(--moxi-space-2) var(--moxi-space-3);
                            min-width: 0; }
  .s-line .moxi-button { color: var(--moxi-text); }
  .moxi-box > .s-line { min-height: var(--moxi-row-height); }
  /* A running launch's place, cache and Harness cell (its model and launcher's state) are
     longer than a stored row's, and its state words shorter, so the Running table has
     columns of its own while it shows all six. Until the box is 1200 px wide, which the
     page's own width keeps it under, the Harness cell leaves the model out, which the
     opened row shows, and its room goes to State and Cache. */
  @container (min-width: 960px) {
    .s-table.s-running { --moxi-row-columns: minmax(0, 1.28fr) minmax(0, 1.68fr) minmax(0, 2.1fr) minmax(0, 1.26fr)
                         minmax(0, 2.04fr) minmax(0, 1.98fr); }
    .s-running .c-harness .model { display: none; }
    /* Its label is wider than a time of day: it takes the room beside it, not a second line. */
    .s-running .moxi-labels .c-time { padding-right: 0; }
  }
  @container (min-width: 1200px) {
    .s-table.s-running { --moxi-row-columns: minmax(0, 1.28fr) minmax(0, 1.68fr) minmax(0, 2.1fr) minmax(0, 1.26fr)
                         minmax(0, 2.04fr) minmax(0, 3.1fr); }
    .s-running .c-harness .model { display: inline; }
  }
  @container (max-width: 959px) {
    .s-table { --moxi-row-columns: minmax(0, 2.5fr) minmax(0, 1.4fr) minmax(0, 2fr) minmax(0, 1.25fr) minmax(0, 1.5fr); }
    .s-table .c-harness { display: none; }
  }
  @container (max-width: 779px) {
    .s-table { --moxi-row-columns: minmax(0, 2.5fr) minmax(0, 2fr) minmax(0, 1.25fr) minmax(0, 1.5fr); }
    .s-table .c-project { display: none; }
  }
  @container (max-width: 619px) {
    .s-table { --moxi-row-columns: minmax(0, 2.5fr) minmax(0, 2fr) minmax(0, 1.25fr); }
    .s-table .c-cache { display: none; }
  }

  /* A row opened in place: label, what it says, and an act at the right end. */
  .det { padding-top: var(--moxi-space-2); border-top: 1px solid var(--moxi-border); font-size: var(--moxi-font-size-sm);
         line-height: 18px; color: var(--moxi-text); cursor: auto; }
  .det .r { display: grid; grid-template-columns: 96px minmax(0, 1fr) auto; padding: 3px 0; align-items: baseline; }
  .det .k, .det .d { color: var(--moxi-text-dim); }
  .det .f { min-width: 0; overflow-wrap: anywhere; }
  .det .tm { color: var(--moxi-text-dim); font-variant-numeric: tabular-nums; margin-right: 8px; }
  .det .x { font-size: var(--moxi-font-size-sm); line-height: 18px; color: var(--moxi-text); padding-left: 18px; }
  .det code { font: 12px/18px var(--moxi-font-mono); color: var(--moxi-text); overflow-wrap: anywhere; }
  .det .sub { display: block; }
  .det .sub + .sub { margin-top: 5px; }
  .det .st { padding: 3px 0; }
  .det .st.dim { color: var(--moxi-text-dim); }
  .det .foot { display: flex; flex-wrap: wrap; gap: 4px 18px; padding: 9px 0 0 96px; }
  .det .foot a { color: var(--moxi-accent); }
  .det .foot button { font-size: var(--moxi-font-size-sm); line-height: 18px; color: var(--moxi-text-dim); }
  .note { margin-top: var(--moxi-space-3); font-size: var(--moxi-font-size-sm); line-height: 18px;
          color: var(--moxi-text-dim); overflow-wrap: anywhere; }

  @media (max-width: 720px) {
    .find { flex-basis: 100%; max-width: none; }
    .anchor { position: static; }
    .filters { position: relative; }
    .anchor .menu, .anchor[data-filter="harness"] .menu, .anchor[data-filter="when"] .menu { left: 0; right: 0; width: auto; }
    /* The card shows every cell the narrow box hid; an empty one stays hidden. */
    .s-table [slot="cell"]:not(:empty) { display: block; }
    .det .r { grid-template-columns: 76px minmax(0, 1fr) auto; }
    .det .foot { padding-left: 76px; }
  }
  @media (max-width: 480px) {
    .find[data-prompts] { padding-inline: var(--moxi-space-2); }
    .find[data-prompts] moxi-ui-icon { display: none; }
    .find[data-prompts] input::placeholder { font-size: var(--moxi-font-size-xs); }
  }
`;

const NOT_READ = { loading: false, gone: false, failure: null, refused: null, value: null };

/** The user's acts that drop the saved scroll. */
const ACTS = ["wheel", "touchstart", "touchmove", "pointerdown", "keydown"] as const;
/** The scroll is written this long after scrolling stops. */
const SCROLL_WAIT_MS = 300;
/** How long a change of launcher's launches or sessions waits before the pin read runs again. */
const PIN_AGAIN_MS = 1000;

export class SessionsList extends LitElement {
  static styles = [kitStyles, STYLES];

  static properties = {
    askRows: { attribute: false },
    line: { type: String },
    turnsRead: { attribute: false },
  };

  askRows: ReadonlyMap<string, WaitingAsk> | null = null;
  turnsRead: LiveRead | null = null;
  refreshTurns?: () => void;
  reportLaunches?: (launches: readonly RunningEntry[]) => void;

  /** A line shown above the list: why the address that led here shows the list. */
  line: string | null = null;

  /** The list's reads and what they hold: the filters, the list, its depth. */
  #reader: ListReader | null = null;
  /** The list is at its own address, so it reads and writes the address and the entry's
   * memory; under an unknown route it does neither. */
  #placed = false;
  /** What the address held that the list does not take, named in the line above it. */
  #dropped: string[] = [];
  /** The rows the entry's memory named, until the list holds rows of its own. */
  #remembered: string[] = [];
  #scroll = new SavedScroll(null);
  /** The scroll's one landing is under way or done. */
  #landing = false;
  /** The find field's text as typed; it becomes the filters' `find` after the wait. */
  #typed = "";
  #menu: FilterKey | null = null;
  /** Whether the Upload panel is open, and the panel: one element, which keeps its run when
   * the list is drawn in another state and the panel moves. */
  #uploading = false;
  #panel: HTMLElement | null = null;
  #folders: Feed<FoldersAnswer> | null = null;
  #narrow = "";
  /** The read of each opened row's session, by the row's key, and the last refresh of it. */
  #sessions = new Map<string, Feed<SessionAnswer>>();
  #sessionReads = new Map<string, Promise<void>>();
  /** The older sessions' group's answers taken when its opened rows were last looked at. */
  #olderTaken = 0;
  /** Whether launcher can resume each opened row's session, by the row's key, as its last
   * answer said; and each opened row's session with the number of the read asked last for
   * it, so an older answer is dropped. */
  #resumable = new Map<string, boolean>();
  #resumeAsked = new Map<string, { session: string; asked: number }>();
  /** The sessions launcher ran at its last value, as `runningKey` writes them. */
  #runningKey = "";
  /** Which `Copy` reads `Copied`: the row's key and what was copied. */
  #copied: string | null = null;
  #copyTimer: ReturnType<typeof setTimeout> | null = null;
  #timer: ReturnType<typeof setInterval> | null = null;
  /** Cancels the find's list read waiting to be sent. */
  #cancelFind = (): void => {};
  #scrollTimer: ReturnType<typeof setTimeout> | null = null;
  /** Launcher's running launches as last read, one read at a time; and the topic's stop. */
  #running: RunningRead | null = null;
  #runningOut = false;
  #runningAgain = false;
  #stopRunning: (() => void) | null = null;
  /** Pin keys a past launch holds, the cursor of the next older page, and whether the log
   * is finished. Null until a walk has committed. One walk at a time; a change meanwhile
   * queues a fresh walk when it asks for one. */
  #pinWalk: PinWalk | null = null;
  #pinOut = false;
  #pinAgain: boolean | null = null;
  #pinTimer: ReturnType<typeof setTimeout> | null = null;
  /** Sessions seen running on this page. A launch that ends keeps its pin until the next
   * past-sessions read names it. */
  #seenRunning = new Set<string>();
  #stopPins: Array<() => void> = [];
  /** cache's records as last read, one read at a time; the topic's stop; and the wait for
   * the next warm record's cold time. */
  #clocks: Clocks | null = null;
  #clocksOut = false;
  #clocksAgain = false;
  #stopClocks: (() => void) | null = null;
  #coldTimer: ReturnType<typeof setTimeout> | null = null;
  /** Settles at the first answer of launcher's running launches, so the scroll lands
   * after the running group above the list is drawn; settled from the start without
   * launcher. */
  #runningFirst: Promise<void> = Promise.resolve();
  /** comms' roster as last read, one read at a time; and the topic's stop. Null where the
   * list doesn't read it, before its first answer, and after a failed read. */
  #roster: unknown = null;
  #rosterOut = false;
  #rosterAgain = false;
  #stopRoster: (() => void) | null = null;
  #runningCame: (() => void) | null = null;

  #shown = (): void => {
    if (document.visibilityState === "visible") this.#readList();
  };
  /** The tab is shown again: the list and cache's records are read. */
  #shownAgain = (): void => {
    if (document.visibilityState !== "visible") return;
    this.#readList();
    void this.#readClocks();
  };
  #pressed = (event: Event): void => {
    if (this.#menu === null) return;
    const inside = event.composedPath().some((node) => node instanceof Element && node.classList.contains("anchor"));
    if (!inside) this.#openMenu(null);
  };
  /** A user's act drops the saved scroll; a press or a key also writes the scroll, so a
   * band pick has it written before the shell moves. */
  #onAct = (event: Event): void => {
    const act = this.#scroll.take(event as Event & Act);
    if (act && (event.type === "pointerdown" || event.type === "keydown")) this.#remember();
  };
  #onScroll = (): void => {
    if (this.#scrollTimer !== null) clearTimeout(this.#scrollTimer);
    this.#scrollTimer = setTimeout(() => {
      this.#scrollTimer = null;
      this.#remember();
    }, SCROLL_WAIT_MS);
  };
  #onPageHide = (): void => this.#remember();

  connectedCallback(): void {
    super.connectedCallback();
    this.#placed = location.pathname === LIST_PATH;
    const address = readAddress(this.#placed ? location.search : "", { projects: this.#projects() });
    const memory = this.#placed ? memoryOf(history.state) : { opened: [], y: null };
    this.#typed = address.filters.find;
    this.#dropped = address.dropped;
    this.#remembered = memory.opened;
    this.#scroll = new SavedScroll(memory.y);
    this.#landing = false;
    this.#reader = new ListReader({ read: readListRoute, onChange: (change) => this.#onChange(change), times });
    document.addEventListener("visibilitychange", this.#shownAgain);
    document.addEventListener("click", this.#pressed);
    for (const type of ACTS) document.addEventListener(type, this.#onAct, { capture: true, passive: true });
    addEventListener("scroll", this.#onScroll, { passive: true });
    addEventListener("pagehide", this.#onPageHide);
    this.#timer = setInterval(this.#shown, REFRESH_MS);
    if (installed("launcher")) {
      this.#runningFirst = new Promise((done) => { this.#runningCame = done; });
      if (!gateway()) this.#stopRunning = subscribe("launcher", RUNNING_TOPIC, (data) => this.#takeRunning(data));
    }
    if (this.#readsPins()) {
      // Each topic's first value is the snapshot the list's own walk already reads.
      // A later value is a change, and one burst of them shares one read.
      const primed = new Set<string>();
      const soon = (topic: string): void => {
        if (!primed.has(topic)) {
          primed.add(topic);
          return;
        }
        this.#soonPins();
      };
      this.#stopPins = [
        subscribe("launcher", "launches", () => soon("launches")),
        subscribe("launcher", "sessions", () => soon("sessions")),
      ];
    }
    if (this.#readsCache()) this.#stopClocks = subscribe("cache", CLOCKS_TOPIC, (data) => this.#takeClocks(data));
    if (this.#readsComms()) {
      this.#stopRoster = subscribe("comms", ROSTER_TOPIC, (data) => {
        if (!this.isConnected) return;
        this.#roster = data;
        this.requestUpdate();
      });
    }
    this.#reader.place(address, memory.opened);
    void this.#readRunning();
    this.refreshTurns?.();
    void this.#readClocks();
    void this.#readRoster();
  }

  disconnectedCallback(): void {
    super.disconnectedCallback();
    this.#reader?.close();
    this.#reader = null;
    this.#folders?.close();
    this.#folders = null;
    for (const feed of this.#sessions.values()) feed.close();
    this.#sessions.clear();
    this.#sessionReads.clear();
    this.#olderTaken = 0;
    this.#resumable.clear();
    this.#resumeAsked.clear();
    this.#runningKey = "";
    if (this.#copyTimer !== null) clearTimeout(this.#copyTimer);
    this.#copyTimer = null;
    document.removeEventListener("visibilitychange", this.#shownAgain);
    document.removeEventListener("click", this.#pressed);
    for (const type of ACTS) document.removeEventListener(type, this.#onAct, { capture: true });
    removeEventListener("scroll", this.#onScroll);
    removeEventListener("pagehide", this.#onPageHide);
    if (this.#timer !== null) clearInterval(this.#timer);
    this.#cancelFind();
    if (this.#scrollTimer !== null) clearTimeout(this.#scrollTimer);
    this.#timer = this.#scrollTimer = null;
    this.#stopRunning?.();
    this.#stopRunning = null;
    for (const stop of this.#stopPins) stop();
    this.#stopPins = [];
    if (this.#pinTimer !== null) clearTimeout(this.#pinTimer);
    this.#pinTimer = null;
    this.#stopClocks?.();
    this.#stopClocks = null;
    this.#clocks = null;
    this.#stopRoster?.();
    this.#stopRoster = null;
    this.#roster = null;
    if (this.#coldTimer !== null) clearTimeout(this.#coldTimer);
    this.#coldTimer = null;
    this.#ranOnce();
  }

  // -- reading -----------------------------------------------------------------------------

  /** Reads the list and launcher's running launches: at connect, when the tab is shown
   * again and on the tick. */
  #readList(): void {
    this.#reader?.readList();
    void this.#readRunning();
    this.refreshTurns?.();
    void this.#readRoster();
  }

  /** Whether the filter line shows `Project` in `Folder`'s place: with projects installed. */
  #projects(): boolean {
    return installed("projects");
  }

  /** Whether the list reads comms' roster: with comms installed, at the desk. */
  #readsComms(): boolean {
    return installed("comms") && !gateway();
  }

  /** Reads comms' roster, where the list reads it; one read at a time, and one more after
   * it when another was asked for meanwhile. A failed read leaves nothing. */
  async #readRoster(): Promise<void> {
    if (!this.#readsComms()) {
      this.#roster = null;
      return;
    }
    if (this.#rosterOut) {
      this.#rosterAgain = true;
      return;
    }
    this.#rosterOut = true;
    try {
      do {
        this.#rosterAgain = false;
        const answer = await api("comms", ROSTER_PATH);
        if (!this.isConnected) return;
        this.#roster = answer.status === 200 ? answer.data : null;
        this.requestUpdate();
      } while (this.#rosterAgain);
    } finally {
      this.#rosterOut = false;
    }
  }

  /** Whether the list reads turns: with turns installed, at the desk. */
  #readsTurns(): boolean {
    return installed("turns") && !gateway();
  }

  /** Whether the list reads cache: with cache installed, at the desk. */
  #readsCache(): boolean {
    return installed("cache") && !gateway();
  }

  /** Reads cache's records, where the list reads cache; one read at a time, and one more
   * after it when another was asked for meanwhile. A failed read leaves nothing. */
  async #readClocks(): Promise<void> {
    if (!this.#readsCache()) {
      this.#clocks = null;
      return;
    }
    if (this.#clocksOut) {
      this.#clocksAgain = true;
      return;
    }
    this.#clocksOut = true;
    try {
      do {
        this.#clocksAgain = false;
        const answer = await api("cache", CLOCKS_PATH);
        if (!this.isConnected) return;
        this.#clocks = clocksRead(answer, Date.now() / 1000);
        this.requestUpdate();
      } while (this.#clocksAgain);
    } finally {
      this.#clocksOut = false;
    }
  }

  /** A value of cache's topic `clocks`; one that can't be read, or one before the first
   * read, reads the route again. */
  #takeClocks(data: unknown): void {
    if (!this.isConnected) return;
    const next = clocksTopic(this.#clocks, data);
    if (next === null) {
      void this.#readClocks();
      return;
    }
    this.#clocks = next;
    this.requestUpdate();
  }

  /** Draws the list again at the next warm record's cold time, so its row turns cold then. */
  #waitForCold(now: number | null): void {
    if (this.#coldTimer !== null) clearTimeout(this.#coldTimer);
    this.#coldTimer = null;
    const at = now === null ? null : nextCold(this.#clocks, now);
    if (at === null || now === null) return;
    this.#coldTimer = setTimeout(() => {
      this.#coldTimer = null;
      this.requestUpdate();
    }, Math.min(Math.max(0, at - now) * 1000 + 50, 2 ** 31 - 1));
  }

  /** Reads launcher's running launches, with launcher installed; one read at a time, and
   * one more after it when another was asked for meanwhile. */
  async #readRunning(): Promise<void> {
    if (!installed("launcher")) {
      this.#running = null;
      this.#ranOnce();
      return;
    }
    if (this.#runningOut) {
      this.#runningAgain = true;
      return;
    }
    this.#runningOut = true;
    try {
      do {
        this.#runningAgain = false;
        const answer = await api("launcher", RUNNING_PATH);
        if (!this.isConnected) return;
        this.#running = runningRead(answer);
        this.#noteRunning();
        this.#ranOnce();
        this.#runningChanged();
        this.requestUpdate();
      } while (this.#runningAgain);
    } finally {
      this.#runningOut = false;
    }
  }

  /** A value of the topic `running`. */
  #takeRunning(data: unknown): void {
    const value = parseRunning(data);
    if (value === null || !this.isConnected) return;
    this.#running = runningRead({ status: 200, data });
    this.#noteRunning();
    this.#ranOnce();
    this.#runningChanged();
    this.requestUpdate();
  }

  /** Whether the list reads which past launches hold a session: with launcher installed,
   * at the desk. The gateway reaches neither the past sessions nor the list. */
  #readsPins(): boolean {
    return installed("launcher") && !gateway();
  }

  /** Sessions this page has seen running, kept so a launch that ends does not lose its pin
   * before the next past-sessions read. */
  #noteRunning(): void {
    for (const key of runningPins(this.#running?.value?.sessions ?? [])) this.#seenRunning.add(key);
  }

  /** The pin keys the rows are matched against: the past-sessions walk, plus every session
   * seen running here. */
  #pinSet(): ReadonlySet<string> | null {
    if (!installed("launcher") || (this.#pinWalk === null && this.#seenRunning.size === 0)) return null;
    const keys = new Set(this.#pinWalk?.held ?? []);
    for (const key of this.#seenRunning) keys.add(key);
    return keys;
  }

  /** Reads the past sessions again a second after a change of those topics. A burst within
   * that second shares the one read. */
  #soonPins(): void {
    if (!this.isConnected || this.#pinTimer !== null) return;
    this.#pinTimer = setTimeout(() => {
      this.#pinTimer = null;
      void this.#walkPins(true);
    }, PIN_AGAIN_MS);
  }

  /** The shown stored rows. A day's program rows count while that line is open. */
  #storedRows(): ListRow[] {
    const state = this.#reader?.state ?? null;
    if (state === null) return [];
    const rows: ListRow[] = [];
    for (const group of state.groups) {
      rows.push(...group.rows);
      const program = group.program;
      if (program?.open) rows.push(...program.rows);
    }
    return rows;
  }

  /** Walks the past sessions. `fresh` starts at the newest page; otherwise the walk goes
   * on from the cursor. A failed page leaves what was committed. One walk at a time. */
  async #walkPins(fresh: boolean): Promise<void> {
    if (!this.#readsPins()) return;
    if (this.#pinOut) {
      this.#pinAgain = fresh || this.#pinAgain === true;
      return;
    }
    this.#pinOut = true;
    try {
      let mode: boolean | null = fresh;
      while (mode !== null && this.isConnected && this.#readsPins()) {
        const fromStart = mode;
        mode = null;
        const finished = await this.#readPins(fromStart);
        if (!finished || !this.isConnected) return;
        if (this.#pinAgain !== null) {
          mode = this.#pinAgain;
          this.#pinAgain = null;
        }
      }
    } finally {
      this.#pinOut = false;
    }
  }

  /** One walk. False when the element is gone and the caller should stop. */
  async #readPins(fresh: boolean): Promise<boolean> {
    const kept = fresh ? null : this.#pinWalk;
    const walk: PinWalk = kept ?? { held: new Set(), before: null, done: false };
    if (!readAnother(this.#storedRows(), this.#seenRunning, walk)) {
      // When the log changes with no stored rows to check, forget its old coverage.
      if (fresh) this.#pinWalk = null;
      return true;
    }
    const next = kept === null ? walk : { ...walk, held: new Set(walk.held) };
    let pages = 0;
    while (this.isConnected && pages < PIN_PAGE_CAP) {
      const answer = await api("launcher", launchedPath(next.before));
      if (!this.isConnected) return false;
      const page = parseLaunched(answer);
      if (page === null) return true;
      takePage(next, page);
      pages += 1;
      if (!readAnother(this.#storedRows(), this.#seenRunning, next)) break;
    }
    if (pages === PIN_PAGE_CAP) next.done = true;
    if (this.isConnected && (this.#reader?.state ?? null) !== null) {
      this.#pinWalk = next;
      this.requestUpdate();
    }
    return true;
  }

  /** After a value of the running launches: when the sessions launcher runs are not those
   * it ran before, asks again whether it can resume each opened row's session. */
  #runningChanged(): void {
    this.reportLaunches?.(this.#running?.value?.sessions ?? []);
    const key = runningKey(this.#running);
    if (key === this.#runningKey) return;
    this.#runningKey = key;
    for (const [row, { session }] of this.#resumeAsked) void this.#readResumable(row, session);
  }

  /** Asks launcher whether it can resume `session`, the session of the opened row `key`;
   * only with launcher installed, at the desk: on the phone Home seats no box. Until the
   * answer comes the row keeps the last one. */
  async #readResumable(key: string, session: string): Promise<void> {
    if (!installed("launcher") || gateway()) return;
    const asked = (this.#resumeAsked.get(key)?.asked ?? 0) + 1;
    this.#resumeAsked.set(key, { session, asked });
    const answer = await api("launcher", pastPath(session));
    if (!this.isConnected || this.#resumeAsked.get(key)?.asked !== asked) return;
    this.#resumable.set(key, canResume(answer, session));
    this.requestUpdate();
  }

  /** The first answer of the running launches has come, or none will. */
  #ranOnce(): void {
    this.#runningCame?.();
    this.#runningCame = null;
  }

  /** After each change of what the reader holds: the opened rows' reads, the writer, the
   * scroll's landing, then a redraw. */
  #onChange(change: Change): void {
    const reader = this.#reader;
    if (reader === null) return;
    if (change === "list") this.#readOpened();
    else if (change === "more" && reader.state !== null) {
      for (const row of unreadOpened(reader.state, new Set(this.#sessions.keys()))) {
        this.#readSession(row.harness, row.session, row.held_in ?? "live");
      }
    }
    this.#readOpenedOlder();
    if (reader.state !== null && (change === "list" || change === "more")) void this.#walkPins(false);
    this.#write();
    this.#land();
    this.requestUpdate();
  }

  /** After a newer list: reads the session of each opened row now shown that has no read,
   * and again of one the list shows changed or whose last read gave no answer. The others'
   * answers stand. */
  #readOpened(): void {
    const state = this.#reader?.state ?? null;
    if (state === null) return;
    for (const key of state.opened) {
      const row = shownRow(state, key);
      const feed = this.#sessions.get(key) ?? null;
      if (row !== null && feed === null) this.#readSession(row.harness, row.session, row.held_in ?? "live");
      else if (feed !== null && readAgain(feed, row)) {
        this.#sessionReads.set(key, feed.refresh());
        const asked = this.#resumeAsked.get(key);
        if (asked !== undefined) void this.#readResumable(key, asked.session);
      }
    }
  }

  /** Reads the session of each opened row of the older sessions' group that has no read:
   * one the address or the entry's memory opened before the group's answer came. A newer
   * answer of the group reads one again as a newer list does a row of its own: when it
   * shows the row changed, or the last read gave no answer. */
  #readOpenedOlder(): void {
    const reader = this.#reader;
    const state = reader?.state ?? null;
    if (reader === null || state === null) return;
    const taken = reader.older.taken;
    const newer = taken !== this.#olderTaken;
    this.#olderTaken = taken;
    for (const key of state.opened) {
      const row = olderShown(reader.older.state, key);
      if (row === null) continue;
      const feed = this.#sessions.get(key) ?? null;
      if (feed === null) this.#readSession(row.harness, row.session, row.held_in ?? OLDER_HELD);
      else if (newer && readAgain(feed, row)) this.#sessionReads.set(key, feed.refresh());
    }
  }

  /** Reads the session a row was opened for; a row of the older sessions' group with
   * their key, and without asking launcher whether it can be resumed. */
  #readSession(harness: string, session: string, heldIn = "live"): void {
    const path = withOlder(sessionPath(harness, session), heldIn === OLDER_HELD);
    const feed = new Feed<SessionAnswer>(() => api("sessions", path), parseSession, () => this.requestUpdate());
    const key = `${harness}/${session}`;
    this.#sessions.set(key, feed);
    this.#sessionReads.set(key, feed.refresh());
    if (heldIn === "live") void this.#readResumable(key, session);
  }

  // -- the address and the entry's memory --------------------------------------------------

  /** The write guard: the list is placed at its own address and still in the panel. */
  #mayWrite(): boolean {
    return mayWrite(location.pathname, this.#placed && this.isConnected);
  }

  /** The one writer of the address: it replaces the entry the list is on, and adds none.
   * Nothing is written while a restore holds its target, or when nothing would change. */
  #write(): void {
    const reader = this.#reader;
    if (reader === null || !this.#mayWrite()) return;
    const search = reader.address();
    if (search !== null && search !== location.search) history.replaceState(history.state, "", LIST_PATH + search);
  }

  /** Writes the entry's memory, the rows opened and the scroll, beside what else it holds;
   * skipped when neither would change. Until the saved scroll has landed or been dropped,
   * the scroll written is the saved one. */
  #remember(): void {
    const reader = this.#reader;
    if (reader === null || !this.#mayWrite()) return;
    const opened = reader.state?.opened ?? this.#remembered;
    const next = withMemory(history.state, { opened, y: this.#scroll.settled ? scrollY : this.#scroll.saved });
    if (next !== null) history.replaceState(next, "", location.href);
  }

  /** The query the list carries to a transcript: the address as it stands. */
  #search(): string {
    return this.#placed ? location.search : "";
  }

  /** At the reads' first stop, once the opened rows then shown have each answered or
   * failed, scrolls once to the saved scroll, cut to the page's height, unless an act of
   * the user's came first. */
  #land(): void {
    const reader = this.#reader;
    if (reader === null || !reader.stopped || this.#landing || this.#scroll.settled) return;
    this.#landing = true;
    const state = reader.state;
    const reads = state === null ? []
      : state.opened.filter((key) => shownRow(state, key) !== null).map((key) => this.#sessionReads.get(key));
    void (async () => {
      await Promise.all(reads);
      await this.#runningFirst;
      await this.updateComplete;
      await new Promise((done) => requestAnimationFrame(done));
      if (this.#reader !== reader) return;
      const y = this.#scroll.land(document.documentElement.scrollHeight - innerHeight);
      if (y !== null) scrollTo(0, y);
    })();
  }

  // -- acts --------------------------------------------------------------------------------

  #toggleRow(row: RowView): void {
    const reader = this.#reader;
    if (reader === null || reader.state === null) return;
    reader.state = toggleOpen(reader.state, row.key);
    this.#sessions.get(row.key)?.close();
    this.#sessions.delete(row.key);
    this.#sessionReads.delete(row.key);
    this.#resumable.delete(row.key);
    this.#resumeAsked.delete(row.key);
    if (reader.state.opened.includes(row.key)) this.#readSession(row.harness, row.session, row.heldIn ?? "live");
    this.#remember();
    this.requestUpdate();
  }

  /** Puts `text` on the clipboard; the act named `what` then reads `Copied` for a while. */
  async #copy(what: string, text: string): Promise<void> {
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      return;
    }
    this.#copied = what;
    if (this.#copyTimer !== null) clearTimeout(this.#copyTimer);
    this.#copyTimer = setTimeout(() => {
      this.#copied = this.#copyTimer = null;
      this.requestUpdate();
    }, COPIED_MS);
    this.requestUpdate();
  }

  /** Takes the filters as the person left them; the reader reads the list again when they
   * make another query. */
  #setFilters(next: Filters): void {
    const reader = this.#reader;
    if (reader === null) return;
    const before = listPath(reader.query());
    reader.setFilters(next);
    if (listPath(reader.query()) !== before && (this.#menu === "folder" || this.#menu === "project")) {
      void this.#folders?.refresh();
    }
    this.requestUpdate();
  }

  #filters(): Filters {
    return this.#reader?.filters ?? NO_FILTERS;
  }

  #type(text: string): void {
    this.#typed = text;
    // The page root counts the list read as out from the keystroke, so a press waits for
    // the list the find draws.
    this.#cancelFind();
    this.#cancelFind = readLater(() => this.#setFilters({ ...this.#filters(), find: this.#typed }),
                                 FIND_WAIT_MS);
    this.requestUpdate();
  }

  #clearFind(): void {
    this.#cancelFind();
    this.#typed = "";
    this.#setFilters({ ...this.#filters(), find: "" });
  }

  #openMenu(key: FilterKey | null): void {
    this.#menu = key;
    this.#folders?.close();
    this.#folders = null;
    this.#narrow = "";
    const reader = this.#reader;
    if ((key === "folder" || key === "project") && reader !== null) {
      const path = key === "folder" ? foldersPath : projectsPath;
      this.#folders = new Feed<FoldersAnswer>(() => readListRoute(path(reader.query())), parseFolders,
                                              () => this.requestUpdate());
      void this.#folders.refresh();
    }
    this.requestUpdate();
  }

  #pick(change: Partial<Filters>): void {
    this.#openMenu(null);
    this.#setFilters({ ...this.#filters(), ...change });
  }

  #range(end: "from" | "to", day: string): void {
    const when = this.#filters().when;
    const kept = when.kind === "range" ? when : { kind: "range" as const, from: null, to: null };
    this.#setFilters({ ...this.#filters(), when: whenOf({ ...kept, [end]: day !== "" ? day : null }) });
  }

  // -- drawing -----------------------------------------------------------------------------

  /** What an opened row shows under its lines, in the row's default slot. */
  protected opened(row: RowView): unknown {
    const state = this.#reader?.state ?? null;
    if (state === null) return nothing;
    const view = openedView(row, this.#sessions.get(row.key) ?? null,
                            { today: state.today, times, roots: state.roots, cacheLink: this.#readsCache(),
                              resumable: this.#resumable.get(row.key) === true });
    const said = (line: SaidView | null, name: string) => (line === null ? nothing
      : html`<div class="r" data-line=${name}><span class="k">${line.label}</span><span class="f">${
          line.time !== null ? html`<span class="tm">${line.time}</span>` : nothing}${line.text}</span><span></span></div>`);
    const copy = (what: string, text: string, words: string, tone: string) => {
      const key = `${row.key} ${what}`;
      return html`<button type="button" class=${tone} data-action=${`copy-${what}`}
        @click=${() => void this.#copy(key, text)}>${this.#copied === key ? COPIED : words}</button>`;
    };
    const { status, subagents, session, cache, resume, transcript, box, cloud } = view;
    const openBox = (event: MouseEvent): void => {
      if (box === null || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      this.#remember();
      navigate("ui", box.route);
    };
    return html`<div class="det" data-part="opened">
      ${status !== null ? html`<p class=${status.state === "waiting" ? "st dim" : "st"} data-line=${status.state}
        role="status">${status.line}</p>` : nothing}
      ${said(view.prompt, "you")}${said(view.reply, "reply")}
      ${this.#liveLines("liveLines" in row ? (row as RunningRowView).liveLines : null)}
      ${subagents !== null ? html`<div class="r" data-line="subagents"><span class="k">${subagents.label}</span><span class="f">
        ${subagents.items.map((sub) => html`<span class="sub" data-line="subagent"><span>${sub.name}</span>${
          sub.facts !== null ? html` <span class="d">· ${sub.facts}</span>` : nothing}${
          sub.last !== null ? html`<br><span class="d">${sub.last}</span>` : nothing}</span>`)}
        ${subagents.notice !== null ? html`<span class="sub d" data-line="subagents-unread">${subagents.notice}</span>` : nothing}
        </span><span></span></div>` : nothing}
      ${session !== null ? html`<div class="r" data-line="session"><span class="k">${session.label}</span><span class="f">${
        session.lead}${session.rest !== null ? html` <span class="d">· ${session.rest}</span>` : nothing}</span><span></span></div>`
        : nothing}
      ${view.kept !== null ? html`<div class="r" data-line="kept"><span class="k"></span><span class="f d">${view.kept}</span><span></span></div>`
        : nothing}
      ${cache !== null ? html`<div class="r" data-line="cache"><span class="k">${cache.label}</span><span class="f">${
        cache.value}${cache.tail !== null ? html` <span class="d">· ${cache.tail}</span>` : nothing}</span>${cache.link !== null
        ? html`<a class="x" href="/m/cache/" data-action="cache" @click=${(event: MouseEvent) => {
            if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
            event.preventDefault();
            this.#remember();
            navigate("cache", "");
          }}>${cache.link}</a>` : html`<span></span>`}</div>` : nothing}
      ${resume !== null ? html`<div class="r" data-line="resume"><span class="k">${resume.label}</span><span class="f"><code>${
        resume.command}</code>${resume.where !== null ? html`<br><span class="d" data-line="where">${resume.where}</span>` : nothing
        }</span>${copy("resume", resume.command, resume.copy, "x")}</div>` : nothing}
      <div class="foot">
        ${box !== null ? html`<a href=${`/m/ui/${box.route}`} data-action="box" @click=${openBox}>${box.text}</a>` : nothing}
        ${cloud !== null ? html`<a href=${cloud.href} target="_blank" rel="noopener noreferrer"
          data-action="claude">${cloud.text}</a>` : nothing}
        ${transcript !== null ? html`<a href=${`/m/sessions/${transcript.route}${this.#search()}`} data-action="transcript"
          @click=${(event: MouseEvent) => {
            if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
            event.preventDefault();
            this.#remember();
            navigate("sessions", transcript.route + this.#search());
          }}>${transcript.text}</a>` : nothing}
        ${copy("id", view.copyId.id, view.copyId.text, "d")}
      </div>
    </div>`;
  }

  /** turns' lines on an opened running row: `Now`, `Agents` and `Prompt box`, each only
   * with its fact. A busy agent's state is in the text colour. */
  #liveLines(lines: LiveOpened | null) {
    if (lines === null) return nothing;
    const line = (name: string, label: string, body: unknown) =>
      html`<div class="r" data-line=${name}><span class="k">${label}</span><span class="f">${body}</span><span></span></div>`;
    const { now, agents, promptBox } = lines;
    return html`${now !== null ? line("now", LIVE_LABELS.now, now) : nothing}${agents !== null ? line("agents", LIVE_LABELS.agents,
      html`${agents.entries.map((agent) => html`<span class="sub" data-line="agent"><span class="d">${agent.text} ·</span> <span
        class=${agent.busy ? "" : "d"}>${agent.state}</span></span>`)}${agents.notKnown !== null
        ? html`<span class="sub d" data-line="agents-unknown">${agents.notKnown}</span>` : nothing}`) : nothing}${
      promptBox !== null ? line("prompt-box", LIVE_LABELS.promptBox, promptBox) : nothing}`;
  }

  protected updated(): void {
    if (components("launcher").some((one) => one.name === "state")) {
      for (const host of this.renderRoot.querySelectorAll<HTMLElement>('[data-part="state"]:not([data-placed])')) {
        host.dataset.placed = "true";
        void place(host, "launcher", "state", { session: host.dataset.session ?? "" });
      }
    }
  }

  render() {
    const reader = this.#reader;
    const status = reader !== null ? statusLine(reader.list) : null;
    const state = reader?.state ?? null;
    const said = addressLine(this.#dropped, { capped: reader?.capped ?? false });
    const address = html`${this.line !== null && this.line !== ""
      ? html`<p class="status" data-line="unknown" role="status">${this.line}</p>` : nothing}${said !== null
      ? html`<p class="status dim" data-line="address" role="status">${said}</p>` : nothing}`;
    // turns' page and Upload are the header's acts in every state of the list.
    const turnsTitle = this.#turnsTitle();
    const uploads = !gateway();
    const panel = uploads && this.#uploading ? this.#uploadPanel() : nothing;
    // Every state draws through one template, so the line above the list and its controls
    // stay the same elements when the first answer lands and a press on one still counts.
    const drawn = (summary: SummaryPart[], tools: unknown, rest: unknown) => html`<div class="moxi-page">${address}${
      this.#header(summary, turnsTitle, uploads)}${panel}${tools}${rest}</div>`;
    if (status?.state === "gone") return drawn([], nothing, this.#status(status));
    if (state === null) return drawn([], nothing, status !== null ? this.#status(status) : nothing);
    const desk = !gateway();
    const clocks = this.#readsCache() ? this.#clocks : null;
    const now = clocks !== null ? serverNow(clocks, Date.now() / 1000) : null;
    this.#waitForCold(now);
    const roster = this.#roster;
    const view = listView(state, { times, launcher: installed("launcher"), running: this.#running,
                                   readsTurns: this.#readsTurns(), turnsRead: this.turnsRead,
                                   asks: this.askRows, launched: this.#pinSet(),
                                   cache: clocks !== null && now !== null ? { clocks, now } : null,
                                   held: roster !== null ? (session) => heldOf(roster, session) : null });
    // The older group gives the list's empty states way while it holds sessions or reads its
    // folders for the first time, and both empty states wait for its first answer to the
    // query; a later ask for the same query, at a read of the list, is not waited for.
    const older = reader !== null ? olderView(reader.older, state, { times }) : null;
    const holds = older !== null && (older.count !== null || older.lines.some((line) => line.key === "reading"));
    const waiting = reader !== null && !reader.older.hasAnswered(state.query);
    const empty = view.empty !== null && !holds ? view.empty : null;
    const filters = filterLine(holds && state.all === 0 ? { ...state, all: 1 } : state, this.#filters(),
                               { times, projects: this.#projects() });
    return drawn(view.summary, filters !== null ? this.#toolbar(filters, view.findHint, state.findsTyped) : nothing,
      html`${status !== null
        ? this.#status(status) : nothing}${reader?.moreStatus != null ? this.#status(reader.moreStatus) : nothing}
      ${empty !== null ? (waiting ? nothing : this.#empty(empty))
        : view.groups.length || view.running !== null || older !== null ? html`<div data-part="groups">
            ${view.running !== null ? this.#runningGroup(view.running, desk) : nothing}
            ${repeat(view.groups, (group) => group.key, (group) => this.#group(group))}${older !== null
            ? this.#olderGroup(older) : nothing}</div>` : nothing}
      ${view.notices.map((notice) => html`<p class="note" data-line="unread" data-harness=${notice.harness}>${notice.line}${
        notice.reason !== null && !gateway() ? html`: <span data-line="reason">${notice.reason}</span>` : nothing}</p>`)}
      ${view.unlisted !== null ? html`<p class="note" data-line="unlisted">${view.unlisted}</p>` : nothing}`);
  }

  /** The header: the title, the summary of the counts, and the acts at the right. */
  #header(summary: SummaryPart[], turnsTitle: string | null, uploads: boolean) {
    const pieces = (part: SummaryPart) => part.pieces.map((piece) => (piece.number ? html`<b>${piece.text}</b>` : piece.text));
    return html`<header class="moxi-header" data-part="header"><div>
        <h1 class="moxi-title">${TITLE}</h1>
        ${summary.length > 0 ? html`<p class="moxi-summary" data-part="summary">${summary.map((part, at) => html`${at > 0
          ? " · " : ""}<span data-line=${part.key}>${pieces(part)}</span>`)}</p>` : nothing}
      </div>${turnsTitle !== null || uploads ? html`<div class="moxi-header-acts" data-part="acts">${turnsTitle !== null
        ? this.#turnsLink(turnsTitle) : nothing}${uploads ? this.#uploadButton() : nothing}</div>` : nothing}</header>`;
  }

  #status(status: StatusLine) {
    return html`<p class=${status.state === "waiting" ? "status dim" : "status"} data-line=${status.state}
      role="status">${status.line}</p>`;
  }

  /** The toolbar: the find field, then the filters, each with its menu, and `Clear`. */
  #toolbar(line: FilterLine, findHint: string, findsTyped: boolean) {
    return html`<div class="moxi-toolbar" data-part="toolbar">
      <div class="find" data-part="find" ?data-prompts=${findsTyped}>
        <moxi-ui-icon name="find"></moxi-ui-icon>
        <input type="text" aria-label=${FIND_LABEL} placeholder=${findHint} autocomplete="off" spellcheck="false"
          .value=${live(this.#typed)} @input=${(event: Event) => this.#type((event.target as HTMLInputElement).value)}>
        ${this.#typed !== "" ? html`<button type="button" class="x" data-action="clear-find"
          @click=${() => this.#clearFind()}>${CLEAR}</button>` : nothing}
      </div>
      <div class="filters" data-part="filters" @keydown=${(event: KeyboardEvent) => {
          if (event.key === "Escape" && this.#menu !== null) this.#openMenu(null);
        }}>
        ${line.filters.map((filter) => html`<span class="f"><span class="k">${filter.label}</span><span class="anchor"
            data-filter=${filter.key}>
            <button type="button" class=${filter.set ? "moxi-button set" : "moxi-button"} data-action="filter"
              aria-haspopup="true" aria-label=${`${filter.label}: ${filter.value}`}
              aria-expanded=${this.#menu === filter.key ? "true" : "false"}
              @click=${() => this.#openMenu(this.#menu === filter.key ? null : filter.key)}>${filter.value}<span
              class="v" aria-hidden="true">▾</span></button>
            ${this.#menu === filter.key ? this.#menuOf(filter.key) : nothing}</span></span>`)}
        ${line.clear !== null ? html`<button type="button" class="moxi-button moxi-quiet" data-action="clear"
          @click=${() => this.#pick({ folder: null, project: null, harness: null, when: { kind: "any" } })}>${
            line.clear}</button>` : nothing}
      </div>
    </div>`;
  }

  /** `Upload`, which opens the Upload panel under the header, or closes it. */
  #uploadButton() {
    return html`<button type="button" class="moxi-button" data-action="upload" aria-expanded=${this.#uploading ? "true" : "false"}
      @click=${() => this.#upload(!this.#uploading)}>${UPLOAD}</button>`;
  }

  #uploadPanel(): HTMLElement {
    if (this.#panel === null) {
      this.#panel = document.createElement("moxi-sessions-upload");
      this.#panel.addEventListener("close", () => this.#upload(false));
      this.#panel.addEventListener("uploaded", () => this.#readList());
    }
    return this.#panel;
  }

  #upload(open: boolean): void {
    this.#uploading = open;
    this.requestUpdate();
  }

  /** The link to turns' page, worded with its title; a plain click shows it in place. */
  #turnsLink(title: string) {
    return html`<a class="moxi-button moxi-quiet" href="/m/turns/" data-action="turns" @click=${(event: MouseEvent) => {
      if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      navigate("turns", "");
    }}>${title}<moxi-ui-icon name="elsewhere"></moxi-ui-icon></a>`;
  }

  /** turns' page's title, where the list links it: turns' page is there, at the desk (turns'
   * routes are not the gateway's). */
  #turnsTitle(): string | null {
    if (gateway()) return null;
    return components("turns").find((one) => one.place === "page")?.title ?? null;
  }

  #item(item: MenuItem<unknown>, pick: () => void) {
    return html`<button type="button" class="mi" role="menuitemradio" aria-checked=${item.checked ? "true" : "false"}
      @click=${pick}><span aria-hidden="true">${item.checked ? "✓" : ""}</span><span class="l">${item.label}</span><span
      class="d">${item.dim ?? ""}</span><span class="t">${item.tail ?? ""}</span></button>`;
  }

  #menuOf(key: FilterKey) {
    const state = this.#reader?.state ?? null;
    if (state === null) return nothing;
    if (key === "harness") {
      const [all, ...rest] = harnessMenu(state, this.#filters());
      return html`<div class="menu" role="menu" data-menu="harness">
        ${all !== undefined ? this.#item(all, () => this.#pick({ harness: null })) : nothing}
        ${rest.length ? html`<hr>` : nothing}
        ${rest.map((item) => this.#item(item, () => this.#pick({ harness: item.value })))}</div>`;
    }
    if (key === "when") {
      const when = whenOf(this.#filters().when);
      const day = (end: "from" | "to"): string => (when.kind === "range" ? when[end] ?? "" : "");
      return html`<div class="menu" role="menu" data-menu="when">
        ${whenMenu(this.#filters()).map((item) => this.#item(item, () => this.#pick({ when: item.value as When })))}
        <hr>
        <div class="range">
          <label>${RANGE_FROM}<input type="date" name="from" .value=${live(day("from"))}
            @change=${(event: Event) => this.#range("from", (event.target as HTMLInputElement).value)}></label>
          <label>${RANGE_TO}<input type="date" name="to" .value=${live(day("to"))}
            @change=${(event: Event) => this.#range("to", (event.target as HTMLInputElement).value)}></label>
        </div></div>`;
    }
    if (key === "project") return this.#projectMenu(state.today);
    const feed = this.#folders;
    const menu = folderMenu(feed?.value ?? null, this.#filters(), this.#narrow, state.today, times, state.home);
    const status = statusLine(feed ?? NOT_READ, "the folders");
    return html`<div class="menu" role="menu" data-menu="folder">
      <input type="text" class="narrow" aria-label=${NARROW_FOLDERS} placeholder=${NARROW_FOLDERS} autocomplete="off"
        spellcheck="false" .value=${live(this.#narrow)}
        @input=${(event: Event) => { this.#narrow = (event.target as HTMLInputElement).value; this.requestUpdate(); }}>
      ${this.#item(menu.all, () => this.#pick({ folder: null }))}
      <hr>
      ${status !== null ? html`<p class="say" data-line=${status.state} role="status">${status.line}</p>` : nothing}
      ${menu.items.map((item) => this.#item(item, () => this.#pick({ folder: item.value })))}
      ${menu.line !== null ? html`<p class="say" data-line="folders">${menu.line}</p>` : nothing}</div>`;
  }

  /** The Project menu: the projects from `/api/folders`, narrowed by what is typed. */
  #projectMenu(today: string) {
    const feed = this.#folders;
    const menu = projectMenu(feed?.value ?? null, this.#filters(), this.#narrow, today, times);
    const status = statusLine(feed ?? NOT_READ, "the projects");
    return html`<div class="menu" role="menu" data-menu="project">
      <input type="text" class="narrow" aria-label=${NARROW_PROJECTS} placeholder=${NARROW_PROJECTS} autocomplete="off"
        spellcheck="false" .value=${live(this.#narrow)}
        @input=${(event: Event) => { this.#narrow = (event.target as HTMLInputElement).value; this.requestUpdate(); }}>
      ${this.#item(menu.all, () => this.#pick({ project: null }))}
      <hr>
      ${status !== null ? html`<p class="say" data-line=${status.state} role="status">${status.line}</p>` : nothing}
      ${menu.items.map((item) => this.#item(item, () => this.#pick({ project: item.value })))}
      ${menu.line !== null ? html`<p class="say" data-line="projects">${menu.line}</p>` : nothing}</div>`;
  }

  /** What stands in the sections' place in a list with no row: no session yet, with the
   * link to Home where launcher is installed, or none that matches. */
  #empty(empty: EmptyView) {
    return html`<moxi-ui-empty data-line="empty" icon=${empty.sentence !== null ? "session" : "find"} line=${empty.line}
        detail=${ifDefined(empty.sentence ?? undefined)}>${empty.start !== null ? html`<a slot="act" class="moxi-button"
        href="/m/ui/" data-action="home" @click=${(event: Event) => {
          event.preventDefault();
          navigate("ui", "");
        }}>${empty.start}</a>` : nothing}</moxi-ui-empty>`;
  }

  /** A row of one cell in a table: `12 more`, the program line, `Earlier`'s line. */
  #line(line: LineView, name: string, act: () => void, expanded: boolean | null = null) {
    return html`<div class="s-line" role="row" data-line=${name}><div role="cell"><span>${line.text}</span><button
      type="button" class="moxi-button moxi-quiet moxi-small" data-action=${name}
      aria-expanded=${ifDefined(expanded === null ? undefined : expanded ? "true" : "false")}
      @click=${act}>${line.act}</button></div></div>`;
  }

  /** The label row of a table. */
  #labels() {
    const columns = columnsOf(this.#projects());
    return html`<div class="moxi-labels" role="row">${columns.map((column) => html`<div role="columnheader"
      class=${`c-${column.key}`}>${column.label}</div>`)}<div role="columnheader"><span
      class="moxi-visually-hidden">${OPEN_COLUMN}</span></div></div>`;
  }

  /** A section's heading: the icon, the words, the count chip and the dim note. With
   * `long`, for words that may not fit the column, the words and the chip are held
   * together: the words wrap and the chip stays after their last line. */
  #head(id: string, icon: string, label: string, count: number | null, note: string | null,
        { long = false }: { long?: boolean } = {}) {
    const words = html`<h2 id=${id} data-line="label"><moxi-ui-icon name=${icon}></moxi-ui-icon>${
      label}</h2>${count !== null ? html`<span class="moxi-chip moxi-count" data-line="group-count">${count}</span>`
      : nothing}`;
    return html`<div class="moxi-section-head">${long ? html`<span class="s-title">${words}</span>` : words}${note !== null
      ? html`<span class="moxi-note" data-line="group-note">${note}</span>` : nothing}</div>`;
  }

  #group(group: GroupView) {
    const program = group.program;
    const id = `group-${group.key}`;
    const rows = group.rows.length > 0 || (program?.rows.length ?? 0) > 0;
    return html`<section class="moxi-section" data-group=${group.key}
        aria-labelledby=${ifDefined(group.label !== null ? id : undefined)}>
      ${group.label !== null ? this.#head(id, "time", group.label, group.count, group.note) : nothing}
      <div class="moxi-box"><div class="moxi-table s-table" role="table"
          aria-labelledby=${ifDefined(group.label !== null ? id : undefined)}
          aria-label=${ifDefined(group.label === null ? FOUND : undefined)}>
        ${rows ? this.#labels() : nothing}
        ${repeat(group.rows, (row) => row.key, (row) => this.#row(row))}
        ${group.more !== null ? this.#line(group.more, "more", () => this.#reader?.showMore(group.key)) : nothing}
        ${program !== null ? html`${this.#line(program, "program", () => this.#reader?.toggleProgram(group.key), program.open)}
          ${repeat(program.rows, (row) => row.key, (row) => this.#row(row))}
          ${program.more !== null ? this.#line(program.more, "program-more", () => this.#reader?.showMoreProgram(group.key)) : nothing}`
          : nothing}
        ${group.earlier !== null ? this.#line(group.earlier, "earlier", () => this.#reader?.showMore(group.key)) : nothing}
      </div></div>
    </section>`;
  }

  /** The older sessions' group: its heading, the closed line or its rows, and its lines. */
  #olderGroup(group: OlderView) {
    const id = `group-${OLDER}`;
    const program = group.program;
    const rows = group.rows.length > 0 || (program?.rows.length ?? 0) > 0;
    const older = this.#reader;
    return html`<section class="moxi-section" data-group=${OLDER} aria-labelledby=${id}>
      ${this.#head(id, "time", group.label, group.count, group.note, { long: true })}
      <div class="moxi-box">${group.closed !== null || rows || group.more !== null || program !== null
        ? html`<div class="moxi-table s-table" role="table" aria-labelledby=${id}>
        ${rows ? this.#labels() : nothing}
        ${group.closed !== null ? this.#line(group.closed, "older", () => older?.openOlder(), false) : nothing}
        ${repeat(group.rows, (row) => row.key, (row) => this.#row(row))}
        ${group.more !== null ? this.#line(group.more, "more", () => older?.showMoreOlder()) : nothing}
        ${program !== null ? html`${this.#line(program, "program", () => older?.toggleOlderProgram(), program.open)}
          ${repeat(program.rows, (row) => row.key, (row) => this.#row(row))}
          ${program.more !== null ? this.#line(program.more, "program-more", () => older?.showMoreOlderProgram()) : nothing}`
          : nothing}</div>` : nothing}${group.lines.map((line) => html`<p class="s-line" data-line=${`older-${line.key}`}
          role="status">${line.text}</p>`)}${group.refused !== null
        ? html`<p class="s-line" data-line="older-refused" role="status">${group.refused}</p>` : nothing}
      </div>
    </section>`;
  }

  /** The launches running now: a heading and their table, or a line in its place. */
  #runningGroup(group: RunningGroupView, desk: boolean) {
    const id = "group-running";
    return html`<section class="moxi-section" data-group="running" aria-labelledby=${id}>
      ${this.#head(id, "session", group.label, group.rows.length > 0 ? group.count : null, group.note)}
      <div class="moxi-box">${group.rows.length > 0 ? html`<div class="moxi-table s-table s-running" role="table"
          aria-labelledby=${id}>
          ${this.#labels()}
          ${repeat(group.rows, (row) => row.key, (row) => this.#row(row, row))}</div>` : nothing}${group.line !== null
        ? html`<p class="s-line" data-line="running-unread" role="status">${group.line}${
          group.reason !== null && desk ? html`: <span data-line="reason">${group.reason}</span>` : nothing}</p>` : nothing}
      </div>
    </section>`;
  }

  /** The Session cell: the row's name, and on a row a launch holds, ui's pin over the
   * name's end. The gateway draws the name alone. */
  #sessionName(row: RowView) {
    if (row.pin === undefined || gateway()) return row.name;
    return html`${row.name}<moxi-ui-pin kind=${PIN_KIND} key=${row.pin} label=${row.name}></moxi-ui-pin>`;
  }

  /** One session's row of the table: its six cells, then what it shows opened. Each cell's
   * template holds no space of its own, so a cell with nothing in it is empty. */
  #row(row: RowView, running: RunningRowView | null = null) {
    const toggle = (): void => this.#toggleRow(row);
    const { state } = row;
    const chip = running !== null && row.session !== ""
      ? keyed(row.session, html`<span data-part="state" data-session=${row.session}></span>`) : nothing;
    return html`<moxi-ui-row layout="table" ?toggles=${row.opens} data-key=${row.key}
        data-request=${ifDefined(running?.request)} name=${row.name} where=${ifDefined(row.where ?? undefined)}
        fact=${ifDefined(row.fact ?? undefined)} ?fact-heavy=${row.factHeavy} lead=${ifDefined(row.lead ?? undefined)}
        ?lead-heavy=${row.leadHeavy} lead-more=${ifDefined(running?.leadMore ?? undefined)}
        time=${ifDefined(row.time ?? undefined)} said-by=${ifDefined(row.saidBy ?? undefined)}
        rest=${ifDefined(row.rest ?? undefined)} note=${ifDefined(row.note ?? undefined)} ?open=${row.open}
        @moxi-row-toggle=${toggle}><div slot="cell" role="cell" class="c-session name">${this.#sessionName(row)}</div><div slot="cell"
        role="cell" class="c-project where">${row.where ?? nothing}</div><div slot="cell" role="cell" class="c-state"
        data-label="State"><span class="moxi-state"><moxi-ui-mark plain state=${state.mark}></moxi-ui-mark><span
        class=${state.heavy ? "words moxi-need" : "words"}>${state.words}</span></span>${state.more !== null
        ? html`<span class="more">${state.more}</span>` : nothing}</div><div slot="cell" role="cell" class="c-time"
        data-label="Last message">${row.time ?? nothing}</div><div slot="cell" role="cell" class="c-cache"
        data-label="Cache">${row.fact !== null ? html`<span class=${row.factHeavy ? "moxi-need" : ""}>${row.fact}</span>`
        : nothing}</div><div slot="cell" role="cell" class="c-harness" data-label="Harness">${row.harnessName}${row.model
        !== null ? html`<span class="model"> · ${row.model}</span>` : nothing}${chip}</div>
      ${row.typed !== null ? html`<div slot="cell" role="cell" class="typed-match">${YOU_TYPED} ${
        row.typed.map((piece) => piece.match ? html`<b>${piece.text}</b>` : piece.text)}</div>` : nothing}
      ${row.open /* noqa: MX7 -- opened draws the opened row */ ? this.opened(row) : nothing}
    </moxi-ui-row>`;
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, SessionsList);
