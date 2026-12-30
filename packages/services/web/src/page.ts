// <moxi-services-page route="...">: services' panel, drawn with the kit's `kitStyles` in
// the page's column (`.moxi-page`). Under the shell's top line, from top to bottom:
//
// - The header: `Services`; under it one summary line (`Nothing is down.` with the done
//   mark, or how many are down with the failed mark, the total count, any rows it can't
//   tell and `read <time>`); `Add a service` at the right (desk only).
// - Four tiles under the header (Running, On schedule, Off, Down), each with its mark,
//   figure and dim line; no tile takes a state colour except through its mark.
// - The toolbar: a find field over name, project, module, description and command (`/`
//   focuses it via `listKeys`), a `<moxi-ui-switch>` for All, Daemons and Timers with
//   counts, and (when active) the project filter (`Project <key> ▾`, `<n> of <m> services`
//   and `Show all`). Find and the kind control only narrow the rows shown.
// - One boxed table (`role="table"`), with columns Service (mark and name), What it does,
//   Kind, State, the closed row's one act, and the chevron. Groups are heading rows in
//   order: rows that rise (`Needs attention`), then the projects, `No project` or `Yours`,
//   then `Moxi`. Under 960 px of box What it does goes first, then Kind; at 720 px and
//   under each row is a stacked card with its column labels. Each row is a
//   `<moxi-ui-row layout="table">`: its chevron (or a click on its line) opens it in
//   place, and its `note` draws the problem line under a risen row in trouble.
// - The address (`address.ts`): the route opens the page (`""`), a row (`row/<id>`), the
//   panel on one of its two ways (`add`, `adopt`), the filter to one project's rows
//   (`project/<key>`, with projects installed), or both (`project/<key>/row/<id>`). One
//   thing is open at a time, and the page rewrites the browser's address with
//   `history.replaceState` whenever what is open changes, so Back leaves the page. A route
//   is opened once the rows are read; one naming a row or project the page doesn't have
//   opens the page with nothing open, and one dim line at the foot says so.
// - The list's states: nothing for 400 ms, then `Reading…`; a page server that isn't
//   answering, a store that can't be read and a supervisor that can't be read draw one
//   `<moxi-ui-notice kind="failure">` each with today's words, with the last rows dim
//   under it where they stay today; no row of the operator's draws `<moxi-ui-empty>` in
//   `Yours`' place with what a service is and `Add a service`.
// - A row opened draws its labelled lines (`opened-model.ts`) from its own read,
//   `/api/row`, and slots' server's `/api/ends`; then, once those reads have answered, its
//   foot's acts and a Moxi row's links, so a line those answers add never moves them.
//   The rows under it do move then, so a press on a button or link that came up off it,
//   inside the box it went down on, still counts (`press.ts`).
// - The acts (`acts-model.ts`), at the desk: at most one bordered small button in the
//   closed row's Act cell (pressing it doesn't open the row), the rest in the opened row's
//   foot, by the row's cause and kind. A press is a plain `/api/act` with a job key minted
//   for it; while its job runs the row's fact says what is being done and every act is off;
//   an act that didn't hold keeps the row open and says so in `State`, with its lines and
//   the act again. The acts that can hurt or spend ask once, in place, under the opened
//   row's foot: Remove of the user's row (what goes, what stays, and the command that adds
//   a written row again), a run of a row whose runs launch a session, and a Stop or Restart
//   of slots' server while its slots hold something or can't be read, read from `/api/ends`
//   on the press and sent with what it showed; the server's guard refuses one whose count
//   has grown, and the page reads the slots again and asks anew. Beside `/api/ends`, with
//   launcher installed, its warning reads launcher's running launches and, with turns
//   installed too, turns' sessions. It waits briefly for the reads that can add names
//   or facts to the warning (`slots-model.ts`). `/api/ends` supplies the consent count.
//   UI's shell offers no Stop (its opened row gives the command). After its Restart the
//   page reloads once the shell answers again.
// - The phone, where the shell runs its acts, offers the desk's row acts but Remove, each
//   through the shell's sheet and the act's kept confirmed route: the sheet says the
//   desk's confirm without its redacted words, and slots' server's Stop and Restart give
//   the count they end and send it. Where it runs none, the phone shows no act and no
//   chevron; the shell says it only reads here.
// - The panel (`panel.ts`), from `Add a service` or the `add` and `adopt` addresses, at the
//   window's right edge (moving the page column aside at 1100 px and up): a command to
//   run, or a unit already on this computer to adopt, with the kind asked where the system
//   can't tell it. Its button is one plain `/api/add`, no sheet, followed to its end like
//   an act; the server checks it again. A done add leaves the panel open, its form empty,
//   saying so.
//
// Each act runs as a job on services' page server: the page reads the job's status link
// once a second until it ends, shows its lines under the row, and keeps every act's
// control off while one runs, since the server runs its acts one at a time anyway. When a
// job ends the page reads the rows again. Otherwise it reads `/api/rows` when it opens and
// when its tab is shown again, and follows the topic `rows`.
//
// At the desk, when a listed row's runs launch sessions, the page also reads launcher's
// recent launches once for the whole list, when the list is first read and again when
// such a row's newest run changes. It does not read them on a later rows event that
// leaves those runs as they were, and it reads none when no such row is listed. With a
// launch that names a session and usage installed, it then reads usage's sessions, a
// page at a time, until each of those sessions is found or the pages end. Each read
// waits briefly (`slots-model.ts`). A read that fails or is late leaves the row as the
// list gave it. The phone reads neither.
//
// On the phone the panel, the projects list and Remove are left out: from the phone a
// service is acted on, never added or removed.

import { css, html, LitElement, nothing, unsafeCSS } from "lit";
import { keyed } from "lit/directives/keyed.js";
import { repeat } from "lit/directives/repeat.js";
import {
  api, components, confirm, gateway, gatewayActs, installed, kitStyles, listKeys, navigate, subscribe, times,
  WaitClock,
} from "/m/ui/client.js";

import { logRow, NO_SUCH_ADDRESS, NOTHING_OPEN, parseRoute, pathToWrite, resolve, rowRoute } from "./address.ts";
import type { Address } from "./address.ts";

import {
  actsOf, APPROVED_OFF, approvalActs,
  inUse,
  jobSaid, phoneActs, phoneRoute, phoneSheet, putBackActs, removeConfirm, runningFact, SHELL,
  SHELL_RESTART, slotsConfirm,
  STOP_LASTS, transportSaid, usageConfirm, warned,
} from "./acts-model.ts";
import type { Act as RowAct, Confirm, Ends, Sends } from "./acts-model.ts";
import type { When } from "./facts.ts";
import { Feed, parseEnds, parseOne, parseProjects, parseRows, parseStatus, saidOf, serviceName, statusPathOf } from "./feed.ts";
import type { Projects, Row, Rows, Status } from "./feed.ts";
import {
  ADD_A_SERVICE, COLUMNS, filtered, headerOf, kindCounts, listShape, narrowRows, NEEDS_ATTENTION, noServiceBelongs,
  NOTHING_ADDED, noticeOf, pageState, problemLines, PROJECT, projectKeys, READING_AFTER_MS, SHOW_ALL, tilesOf,
  WHAT_A_SERVICE_IS, YOURS,
} from "./list-model.ts";
import type { HeaderSummary, KindFilter, ListShape, PageState, RowView, TileView } from "./list-model.ts";
import { droppedLines, followLog, logLines, logPath, logStyles, parseLog } from "./log.ts";
import type { LogLine, LogValue } from "./log.ts";
import { approving, footLinks, openedLines, PUT_BACK_ASK, puttingBack, YOU_APPROVED } from "./opened-model.ts";
import type { Approve, Line, MoreLine, One, Opened, PutBack, Restarted } from "./opened-model.ts";
import { outcomeSaid, statusLost, statusSaid } from "./views.ts";
import type { Said } from "./views.ts";
import { PANEL_WIDTH_PX } from "./panel.ts";
import { keepPresses } from "./press.ts";
import { NAMES_WAIT_MS, parseInSlots, parseTurns, RUNNING_PATH, SESSIONS_PATH, slotNames } from "./slots-model.ts";
import {
  closedLaunch, newestRunKey, nextUsageSkip, parseLaunches, parseUsagePage, RUN_SESSIONS_PATH,
  sessionKey, showsLaunchFacts, usagePath, usageWindow, wantedSessions,
} from "./runs-model.ts";
import type { Launch, SessionSum } from "./runs-model.ts";
import { addRefused } from "./panel-model.ts";
import type { addBody, Way } from "./panel-model.ts";

/** What the panel sends: `/api/add`'s body, or the line saying what it still needs. */
type Built = ReturnType<typeof addBody>;

const TAG = "moxi-services-page";
const TITLE = "Services";
const ACT_LABEL = "Act";
const OPEN_LABEL = "Open";

/** How often a running job is read. */
const JOB_POLL_MS = 1000;
/** After this many failed reads in a row the page stops reading a job. */
const JOB_TRIES = 5;
/** Where the page's line about the add form goes. */
const ADD = "add";

/** The window's width from which the panel moves the column; under it the panel lies over
 * the page. */
const SIDE_FROM_PX = 1100;

const STYLES = css`
  :host { display: block; min-width: 0; color: var(--moxi-text); font-family: var(--moxi-font-sans); font-size: 14px;
          line-height: 20px; }
  * { box-sizing: border-box; }
  p { margin: 0; overflow-wrap: anywhere; }
  code { font-family: var(--moxi-font-mono); font-size: var(--moxi-font-size-sm); overflow-wrap: anywhere; }
  .dim { color: var(--moxi-text-dim); font-size: var(--moxi-font-size-sm); }
  .muted { color: var(--moxi-text-dim); }
  .note { font-size: var(--moxi-font-size-sm); }
  .moxi-page { font-size: 14px; line-height: 20px; }
  /* Beside the add panel, where the window has the room, the host leaves the panel's
     width clear at the right edge; under that width the panel lies over the page. */
  @media (min-width: ${unsafeCSS(SIDE_FROM_PX)}px) {
    :host([data-side]) { margin-right: ${unsafeCSS(PANEL_WIDTH_PX)}px; }
  }

  .moxi-summary moxi-ui-mark { margin-right: 6px; vertical-align: -1px; }
  .notice-wrap { margin-bottom: var(--moxi-space-5); }
  p.state, p.foot { margin: var(--moxi-space-4) 0 0; padding: 0 2px; overflow-wrap: anywhere; }
  p.foot { color: var(--moxi-text-dim); }

  /* Four summary tiles: 4 across on desk, 2x2 as the page narrows, 1 column on a phone. */
  .tiles { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: var(--moxi-space-3);
           margin-bottom: var(--moxi-space-5); }
  .tiles .moxi-tile { padding: 14px 16px 16px; }
  .tile-head { display: flex; align-items: center; gap: 6px; }
  .tiles .moxi-figure { margin-top: 4px; }
  .tile-sub { margin-top: 2px; color: var(--moxi-text-dim); font-size: 13px; line-height: 18px; }
  @media (max-width: 900px) {
    .tiles { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  }
  @media (max-width: 480px) {
    .tiles { grid-template-columns: minmax(0, 1fr); gap: var(--moxi-space-2); }
    .tiles .moxi-tile { padding: 12px 14px; }
    .tiles .moxi-figure { font-size: 24px; line-height: 30px; }
  }

  /* Toolbar: find field with / hint, kind segmented switch, and project filter when active. */
  .find-box { display: inline-flex; align-items: center; gap: 8px; flex: 1 1 260px; max-width: 440px; min-width: 0;
              height: 36px; padding: 0 var(--moxi-space-3); border: 1px solid var(--moxi-border-strong);
              border-radius: var(--moxi-radius); background: var(--moxi-bg-raised); color: var(--moxi-text-dim); }
  .find-box:focus-within { outline: 2px solid var(--moxi-accent); outline-offset: 1px; }
  .find-box moxi-ui-icon { flex: none; color: var(--moxi-text-dim); }
  .find-box input { flex: 1 1 auto; min-width: 0; height: 34px; padding: 0; border: 0; background: none;
                    color: var(--moxi-text); font: inherit; outline: none; }
  .find-box input:focus-visible { outline: none; }
  .find-box .key-hint { flex: none; padding: 0 5px; border: 1px solid var(--moxi-border); border-radius: 4px;
                        color: var(--moxi-text-dim); font: 12px/18px var(--moxi-font-mono); }
  .kind-switch { min-height: 36px; background: var(--moxi-bg-raised); border-color: var(--moxi-border-strong); }
  .kind-switch moxi-ui-segment { padding: 8px 10px; font-size: 14px; }
  .kind-switch .seg-n { margin-left: 5px; color: var(--moxi-text-dim); font-variant-numeric: tabular-nums; }

  .filt { display: inline-flex; flex-wrap: wrap; align-items: center; gap: 6px 12px; margin-left: auto; min-width: 0; }
  .filt .k { margin-right: 6px; color: var(--moxi-text-dim); font-size: 13px; }
  .filt .sep { color: var(--moxi-text-dim); }
  .filt .n { display: inline-flex; align-items: center; gap: 8px; color: var(--moxi-text-dim); font-size: 13px;
             font-variant-numeric: tabular-nums; }
  .filt .pick { position: relative; display: inline-flex; align-items: center; }
  .filt .v { margin-left: 4px; color: var(--moxi-text-dim); }
  .filt .menu { position: absolute; z-index: 2; top: calc(100% + 6px); left: 0; display: grid; min-width: 160px;
                padding: 6px 0; border: 1px solid var(--moxi-border-strong); border-radius: var(--moxi-radius);
                background: var(--moxi-bg-raised); }
  .filt .menu button { padding: 4px 12px; border: 0; background: none; color: var(--moxi-text); font: inherit;
                       text-align: left; cursor: pointer; }
  .filt .menu button:hover { background: var(--moxi-bg-hover); }
  .filt .menu button[aria-current="true"] { font-weight: 600; }
  @media (max-width: 720px) {
    .find-box { flex: 1 1 100%; max-width: none; }
    .find-box .key-hint { display: none; }
    .filt { margin-left: 0; width: 100%; justify-content: space-between; }
  }
  .tm-whole { white-space: nowrap; }

  /* The last rows kept while the server doesn't answer or the supervisor can't be read:
     every word dim. */
  .grps.dim { --moxi-text: var(--moxi-text-dim); color: var(--moxi-text-dim); }

  /* The Services table: Service, What it does, Kind, State, Act (plus chevron).
     Under 960 px of box What it does goes first, then Kind under 800 px. */
  .services-table { --moxi-row-columns: minmax(0, 1.5fr) minmax(0, 1.8fr) minmax(0, 1.3fr) minmax(0, 2fr) 104px; }
  @media (min-width: 721px) {
    @container (max-width: 959px) {
      .services-table { --moxi-row-columns: minmax(0, 1.5fr) minmax(0, 1.3fr) minmax(0, 2fr) 104px; }
      .services-table .c-what { display: none; }
    }
    @container (max-width: 799px) {
      .services-table { --moxi-row-columns: minmax(0, 1.5fr) minmax(0, 2fr) 104px; }
      .services-table .c-kind { display: none; }
    }
  }
  .services-table [role="rowgroup"] + [role="rowgroup"] .moxi-group { border-top: 1px solid var(--moxi-border); }
  .services-table .moxi-group moxi-ui-icon { color: var(--moxi-text-dim); flex: none; }
  .services-table .c-state { font-variant-numeric: tabular-nums; }
  .services-table .c-state .st-text { color: var(--moxi-text); }
  .services-table .c-state .launch { display: block; color: var(--moxi-text-dim); font-weight: 400; }
  .services-table .c-state .launch a { color: var(--moxi-accent); text-decoration: none; }
  .services-table .c-state .launch a:hover { text-decoration: underline; }
  .services-table .c-act { display: flex; justify-content: flex-end; align-items: center; }
  .services-table [slot="cell"] .moxi-button { white-space: nowrap; }
  .services-table [slot="cell"] .moxi-button.w { color: var(--moxi-danger); border-color: var(--moxi-danger); }
  .services-table moxi-ui-row[open] { background: var(--moxi-bg); }
  .services-table .wide { display: block; border-top: 1px solid var(--moxi-border); }
  .services-table .wide > div { padding: 6px 12px 10px; }
  @media (max-width: 720px) {
    .services-table [role="rowgroup"]:first-of-type .moxi-group {
      border-radius: var(--moxi-radius-lg) var(--moxi-radius-lg) 0 0;
    }
    .services-table .c-act { justify-content: flex-start; padding-top: 6px; }
  }

  /* The opened row: a dim label at the left of each line, as today. 96px holds the
     longest label, "On schedule", on one line at 13px. */
  .det { padding: 4px 0 6px; border-top: 1px solid var(--moxi-border); margin-top: 2px; }
  .det .r { display: grid; grid-template-columns: 96px minmax(0, 1fr); gap: 0 8px; padding: 2px 0; }
  .det .k { color: var(--moxi-text-dim); font-size: 13px; white-space: nowrap; }
  .det .f { min-width: 0; }
  .det .d { color: var(--moxi-text-dim); }
  .det p.d { font-size: 13px; }
  .det code { font-size: 12px; }
  .det .code { display: inline-flex; flex-wrap: wrap; align-items: baseline; gap: 0 8px; min-width: 0; }
  .det details.r { display: block; }
  .det details.r > summary { cursor: pointer; }
  .det details.r > .f { padding-left: 104px; }
  .det button.copy { padding: 0; margin: 0; border: 0; background: none; color: var(--moxi-text); font: inherit;
                     font-size: 13px; cursor: pointer; }
  .det button.copy:hover:not(:disabled) { background: none; text-decoration: underline; }
  .det a { color: var(--moxi-accent); text-decoration: none; }
  .det a:hover { text-decoration: underline; }
  .det .foot { display: flex; flex-wrap: wrap; align-items: baseline; gap: 2px 18px; padding: 8px 0 0 104px; }
  .det button.act { padding: 0; margin: 0; border: 0; background: none; font: inherit; font-size: 13px;
                    line-height: 18px; color: var(--moxi-text); cursor: pointer; }
  .det button.act.d { color: var(--moxi-text-dim); }
  .det button.act:hover:not(:disabled) { background: none; text-decoration: underline; }
  .det .foot .note { flex: 1 1 14em; text-align: right; font-size: 13px; }
  .det button.act.w { color: var(--moxi-danger); }
  /* An act's confirm, in place under the foot. */
  .det .cf { margin: 10px 0 2px 104px; padding-top: 10px; border-top: 1px solid var(--moxi-border); }
  .det .cf .q { margin: 0; padding-bottom: 4px; font-weight: 600; }
  .det .cf.w .q { color: var(--moxi-danger); }
  .det .cf .btns { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 18px; padding: 10px 0 2px; }
  .det .cf button.btn { padding: 5px 13px; border: 1px solid var(--moxi-border-strong); border-radius: var(--moxi-radius);
                        background: var(--moxi-bg-raised); color: var(--moxi-text); font: inherit; cursor: pointer; }
  .det .cf button.btn:hover:not(:disabled) { background: var(--moxi-bg-hover); }
  .det .cf button.btn.wn { color: var(--moxi-danger); border-color: var(--moxi-danger); }
  .det .cf button.lnk { padding: 0; border: 0; background: none; color: var(--moxi-text-dim); font: inherit; cursor: pointer; }
  .det .cf button.lnk:hover:not(:disabled) { background: none; color: var(--moxi-text); }
  /* The block a press approves, whole, as the operator is asked it. */
  .det pre.blk { margin: 0; font-size: 12px; white-space: pre-wrap; overflow-wrap: anywhere; }
  .det .links { display: flex; flex-wrap: wrap; gap: 2px 18px; padding: 6px 0 0 104px; font-size: 13px; }
  @media (max-width: 720px) {
    .det .r { grid-template-columns: minmax(0, 1fr); }
    .det details.r > .f, .det .links, .det .foot { padding-left: 0; }
    .det .cf { margin-left: 0; }
    .det .foot .note { text-align: left; }
  }
  .said { display: grid; gap: 2px; margin-top: 6px; padding-left: 8px; border-left: 3px solid var(--moxi-border-strong);
           font-size: 13px; line-height: 18px; }
  .said.muted { color: var(--moxi-text-dim); }
  button:disabled { cursor: not-allowed; opacity: 0.6; }
  :focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: 2px; }
`;

/** What the person does that ends the scroll to an address's row: a press (from its
 * start, while it is still under way), a key, a wheel or a touch. Heard on the window, so
 * a press on the shell's own controls counts too. */
const ACTS = ["keydown", "pointerdown", "touchstart", "wheel"] as const;
/** How long `Copied` stands in for `Copy`, in milliseconds. */
const COPIED_MS = 1500;
/** After a Restart of ui's shell, how often and how long the page reads the rows before it
 * reloads, in milliseconds. */
const RELOAD_POLL_MS = 1000;
const RELOAD_FOR_MS = 30_000;

/** What the page last said, and where: a row's id, `ADD`, or null for the page. */
interface Told {
  where: string | null;
  said: Said;
}

/** The opened row's own reads: `/api/row`, `/api/log` at the desk, and `/api/ends` for slots' server. `seen` is
 * the row as the list last gave it, so a change to it reads the row again. */
interface OpenReads {
  id: string;
  seen: string;
  one: Feed<One>;
  ends: Feed<Ends> | null;
  log: Feed<LogValue> | null;
}

interface FullLog {
  id: string;
  one: Feed<One>;
  stop: () => void;
  value: LogValue | null;
}

/** The job the page follows; `act` is the row's act it runs, null for an add or an act
 * sent through the shell's sheet. */
interface Job {
  feed: Feed<Status>;
  label: string;
  where: string;
  fails: number;
  ended: boolean;
  act: RowAct | null;
}

/** What a row's act that didn't hold says in its opened `State`: the heavy line, the job's
 * lines and the act offered again. */
interface Ended {
  where: string;
  heavy: string;
  lines: string[];
  again: { label: string; act: RowAct } | null;
}

/** An act's in-place confirm, open under its row's foot. */
interface Asking {
  where: string;
  act: RowAct;
  confirm: Confirm;
}

/** A job's key for `/api/act`: 32 hex characters, new at each press. */
function mintJob(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

/** Acts whose foot button is in the text colour; the rest are dim. */
const PLAIN_ACTS: ReadonlySet<string> = new Set(["approve", "decline", "put_back", "start", "stop", "restart", "run"]);

/** Keeps a 12-hour clock time (such as `11:30 PM`) together on one line when its cell wraps. */
const TIME_12 = /(\b\d{1,2}:\d{2}(?::\d{2})? [AP]M\b)/g;

function wholeTimes(text: string) {
  const parts = text.split(TIME_12);
  if (parts.length === 1) return text;
  return parts.map((part, at) => (at % 2 === 1 ? html`<span class="tm-whole">${part}</span>` : part));
}

export class ServicesPage extends LitElement {
  static styles = [kitStyles, STYLES, logStyles];

  static properties = {
    route: { type: String },
  };

  route = "";

  #rows: Feed<Rows> | null = null;
  #projects: Feed<Projects> | null = null;
  #stop: (() => void) | null = null;
  /** Stops watching the page's presses (`press.ts`). */
  #presses: (() => void) | null = null;
  /** Stops the `/` shortcut for the find field (`listKeys`). */
  #keys: { stop: () => void } | null = null;
  #job: Job | null = null;
  #jobTimer: ReturnType<typeof setTimeout> | undefined;
  /** An act is being sent, or its confirm sheet is open. */
  #sending = false;
  #told: Told | null = null;
  #ended: Ended | null = null;
  #asking: Asking | null = null;
  /** slots' server's last `/api/ends` read, by the opened row or a press: its Stop and
   * Restart are in the warning colour while it found something in use or couldn't read. */
  #ends: { id: string; ends: Ends } | null = null;
  #reloadTimer: ReturnType<typeof setTimeout> | undefined;
  /** The panel's key: a new one places a fresh panel, its form empty. */
  #panelKey = 0;
  /** Whether the page came through the gateway, on the phone. */
  #phone = false;
  /** Launcher's recent launches for the listed rows, and usage's costs when that read
   * answered. Null until then, and when the read is not made or does not answer. */
  #launches: { launches: Launch[]; costs: ReadonlyMap<string, SessionSum> | null } | null = null;
  /** The marked rows' newest runs the launch read was made for. */
  #launchKey = "";
  /** Bumps when a newer read starts or the page closes, so a late answer is dropped. */
  #launchGen = 0;

  // What is open: the filter's project key, the opened row's id and the add form's way.
  // The route given is opened once the rows are read; `#unknown` is the foot's line for
  // one that named nothing the page has.
  #filter: string | null = null;
  /** The toolbar's find query and kind filter: both only narrow the rows shown. */
  #query = "";
  #kind: KindFilter = "all";
  #open: string | null = null;
  /** The open row as it was when it opened, or when the list first held it: what places it
   * until it closes. Its newest value supplies the text and acts drawn there. */
  #openedAs: Row | null = null;
  #panel: "add" | "adopt" | null = null;
  #pending: Address | null = null;
  #pendingKnown = true;
  #unknown: string | null = null;
  /** The filter's menu of projects is open. */
  #menu = false;
  /** What was opened by its address takes the view once drawn. */
  #scrollTo: "row" | null = null;
  /** The person has pressed, typed or scrolled since the address was taken: what it opens
   * no longer takes the view. */
  #acted = false;
  #onAct = (): void => {
    this.#acted = true;
  };
  /** The first read's wait, for its `Reading…`. */
  #waited = new WaitClock(READING_AFTER_MS);
  #reads: OpenReads | null = null;
  #logId: string | null = null;
  #fullLog: FullLog | null = null;
  #paintedLog: readonly LogLine[] | null = null;
  #logScrollTop: number | null = null;
  /** The text whose `Copy` reads `Copied` for a while. */
  #copied: string | null = null;
  #copyTimer: ReturnType<typeof setTimeout> | undefined;

  #shown = (): void => {
    if (document.visibilityState === "visible") this.#readAll();
  };

  connectedCallback(): void {
    super.connectedCallback();
    this.#phone = gateway();
    const changed = (): void => this.requestUpdate();
    this.#waited.start(changed);
    this.#take(this.route);
    const rows = new Feed<Rows>(() => api("services", "api/rows"), parseRows, () => this.#listed());
    this.#rows = rows;
    void rows.refresh().then(() => {
      if (this.#rows === rows) this.#stop = subscribe("services", "rows", rows.listener());
    });
    if (!this.#phone) {
      this.#projects = new Feed<Projects>(() => api("services", "api/projects"), parseProjects, changed);
      void this.#projects.refresh();
    }
    document.addEventListener("visibilitychange", this.#shown);
    for (const type of ACTS) window.addEventListener(type, this.#onAct, { capture: true, passive: true });
    this.#presses = keepPresses(this);
    this.#keys = listKeys({
      find: () => {
        if (this.#panel !== null) return;
        this.renderRoot.querySelector<HTMLInputElement>('input[data-action="find"]')?.focus();
      },
    });
  }

  disconnectedCallback(): void {
    super.disconnectedCallback();
    for (const feed of [this.#rows, this.#projects, this.#job?.feed]) feed?.close();
    this.#dropReads();
    this.#setLog(null);
    this.#rows = this.#projects = null;
    clearTimeout(this.#copyTimer);
    this.#job = null;
    this.#stop?.();
    this.#stop = null;
    clearTimeout(this.#jobTimer);
    this.#waited.stop();
    clearTimeout(this.#reloadTimer);
    document.removeEventListener("visibilitychange", this.#shown);
    for (const type of ACTS) window.removeEventListener(type, this.#onAct, { capture: true });
    this.#launchGen += 1;
    this.#presses?.();
    this.#presses = null;
    this.#keys?.stop();
    this.#keys = null;
  }

  protected willUpdate(changed: Map<PropertyKey, unknown>): void {
    if (changed.has("route") && this.isConnected) {
      this.#take(this.route);
      this.#openPending();
    }
    this.#readOpen();
    this.#saveLogScroll();
  }

  /** The opened row's own reads: `/api/row` when it opens and whenever the list gives its
   * row a new value, and the log preview and slots' ends when it opens. Closing it drops them. */
  #readOpen(): void {
    const id = this.#open;
    const row = id === null ? undefined : this.#rows?.value?.rows.find((item) => item.id === id);
    const reads = this.#reads;
    if (row === undefined || !this.isConnected) {
      if (reads !== null && (id === null || reads.id !== id)) this.#dropReads();
      return;
    }
    const seen = JSON.stringify(row);
    if (reads !== null && reads.id === row.id) {
      if (reads.seen === seen) return;
      reads.seen = seen;
      void reads.one.refresh();
      return;
    }
    this.#dropReads();
    const changed = (): void => this.requestUpdate();
    const query = `?id=${encodeURIComponent(row.id)}`;
    const fresh: OpenReads = {
      id: row.id, seen,
      one: new Feed<One>(() => api("services", `api/row${query}`), parseOne, changed),
      ends: null,
      log: this.#phone ? null : new Feed(() => api("services", logPath(row.id, 5)), parseLog, changed),
    };
    if (row.ends_slots) {
      const ends: Feed<Ends> = new Feed<Ends>(() => api("services", `api/ends${query}`), parseEnds, () => {
        if (ends.value !== null && ends.failure === null) this.#ends = { id: row.id, ends: ends.value };
        changed();
      });
      fresh.ends = ends;
    }
    this.#reads = fresh;
    void fresh.one.refresh();
    void fresh.ends?.refresh();
    void fresh.log?.refresh();
  }

  #dropReads(): void {
    this.#reads?.one.close();
    this.#reads?.ends?.close();
    this.#reads?.log?.close();
    this.#reads = null;
  }

  /** Puts `text` on the clipboard; its `Copy` then reads `Copied` for a while. */
  async #copy(text: string): Promise<void> {
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      return;
    }
    this.#copied = text;
    clearTimeout(this.#copyTimer);
    this.#copyTimer = setTimeout(() => {
      this.#copied = null;
      this.requestUpdate();
    }, COPIED_MS);
    this.requestUpdate();
  }

  protected updated(): void {
    const log = this.#logScroller();
    if (log !== null) log.scrollTop = this.#logScrollTop ?? log.scrollHeight;
    const panel = this.renderRoot.querySelector<HTMLElement>("moxi-services-panel");
    this.toggleAttribute("data-side", panel !== null && !panel.hidden);
    const to = this.#scrollTo;
    if (to === null) return;
    this.#scrollTo = null;
    // Dropped, not put off, once the person has acted: a late scroll would move the page
    // under their next press.
    if (this.#open !== null && !this.#acted) {
      this.renderRoot.querySelector(`.item[data-id="${CSS.escape(this.#open)}"]`)?.scrollIntoView({ block: "nearest" });
    }
  }

  #readAll(): void {
    void this.#rows?.refresh();
    void this.#projects?.refresh();
  }

  // -- the address -------------------------------------------------------------------------

  /** Takes `route` as the address to open once the rows are read. A new address scrolls
   * to what it opens until the person acts. */
  #take(route: string): void {
    this.#acted = false;
    const id = logRow(route ?? "");
    this.#setLog(id);
    if (id !== null) {
      this.#pending = null;
      this.#setOpen(null);
      this.#panel = null;
      return;
    }
    const { address, known } = parseRoute(route ?? "");
    this.#pending = address;
    this.#pendingKnown = known;
  }

  /** The rows were read: an opened row that is no longer listed closes, one the list now
   * holds for the first time takes its place, and a route given before they were read is
   * opened. */
  #listed(): void {
    const value = this.#rows?.value ?? null;
    if (value !== null && value.state === "up" && this.#rows?.failure === null && this.#open !== null
        && !value.rows.some((row) => row.id === this.#open)) {
      this.#setOpen(null);
      this.#write();
    }
    this.#setOpen(this.#open);
    this.#openPending();
    this.#readLaunches();
    this.requestUpdate();
  }

  /** Reads launcher's recent launches once for the list, and usage's costs when a launch
   * names a session. The phone reads neither. A list with no marked row reads neither,
   * and a later rows event reads again only when a marked row's newest run changed. */
  #readLaunches(): void {
    if (this.#phone) return;
    const value = this.#rows?.value ?? null;
    if (value === null || value.state !== "up" || this.#rows?.failure !== null) return;
    const key = newestRunKey(value.rows);
    if (key === this.#launchKey) return;
    this.#launchKey = key;
    this.#launches = null;
    this.#launchGen += 1;
    if (key === "" || !installed("launcher")) return;
    void this.#fetchLaunches(this.#launchGen, value.rows);
  }

  /** One launcher read, then usage's pages. Launcher gets `NAMES_WAIT_MS` and usage
   * shares a second wait of that length across all its pages. A launcher read that
   * fails or is late leaves the rows as they were. A usage read that fails or is late
   * keeps the sessions' names and shows no cost. */
  async #fetchLaunches(gen: number, rows: Row[]): Promise<void> {
    const current = (): boolean => gen === this.#launchGen && this.isConnected;
    const within = <V>(read: Promise<V | null>): Promise<V | null> => Promise.race([
      read.catch(() => null),
      new Promise<null>((done) => { setTimeout(() => done(null), NAMES_WAIT_MS); }),
    ]);
    const body = await within(api("launcher", RUN_SESSIONS_PATH)
      .then((answer) => (answer.status === 200 ? answer.data : null)));
    if (!current()) return;
    const launches = body === null ? null : parseLaunches(body);
    if (launches === null) return;
    const marked = new Set(rows.filter(showsLaunchFacts).map((row) => row.id));
    const wanted = wantedSessions(launches, marked);
    let costs: ReadonlyMap<string, SessionSum> | null = null;
    if (wanted.size > 0 && installed("usage")) {
      const window = usageWindow(Date.now());
      const deadline = performance.now() + NAMES_WAIT_MS;
      costs = await within(this.#readUsage(window.since, window.until, wanted,
                                           () => current() && performance.now() < deadline));
      if (!current()) return;
    }
    this.#launches = { launches, costs };
    this.requestUpdate();
  }

  /** usage's sessions, from the first page, until every wanted session is found or the
   * pages end. Null when a page fails or the read can no longer ask for another page. */
  async #readUsage(since: string, until: string, wanted: ReadonlySet<string>,
                   mayRead: () => boolean): Promise<Map<string, SessionSum> | null> {
    const found = new Map<string, SessionSum>();
    const seen = new Set<string>();
    let skip = 0;
    for (;;) {
      if (!mayRead()) return null;
      const answer = await api("usage", usagePath(since, until, skip));
      if (answer.status !== 200) return null;
      const page = parseUsagePage(answer.data);
      if (page === null) return null;
      for (const row of page.rows) {
        const key = sessionKey(row.harness, row.sessionId);
        if (!wanted.has(key) || seen.has(key)) continue;
        seen.add(key);
        found.set(key, row);
      }
      const next = nextUsageSkip(skip, page, wanted, seen);
      if (next === null) return found;
      skip = next;
    }
  }

  /** Opens the route given, once the rows have been read. */
  #openPending(): void {
    const address = this.#pending;
    const value = this.#rows?.value ?? null;
    if (address === null || value === null || value.state !== "up" || this.#rows?.failure !== null) return;
    this.#pending = null;
    const keys = installed("projects") ? projectKeys(value.rows) : null;
    const found = resolve(address, value.rows.map((row) => row.id), keys, !this.#phone);
    this.#unknown = this.#pendingKnown ? found.unknown : NO_SUCH_ADDRESS;
    this.#filter = found.address.project;
    this.#setOpen(found.address.row);
    this.#panel = found.address.panel;
    this.#menu = false;
    if (this.#panel === null && this.#open !== null) {
      this.#scrollTo = "row";
    }
    this.#write();
    this.requestUpdate();
  }

  /** What is open, as an address. */
  #address(): Address {
    if (this.#panel !== null) return { ...NOTHING_OPEN, panel: this.#panel };
    return { project: this.#filter, row: this.#open, panel: null };
  }

  /** Puts what is open in the browser's address, rewriting the entry the page is on. */
  #write(): void {
    if (this.#logId !== null) return;
    const path = pathToWrite(this.#address(), location.pathname);
    if (path !== null) history.replaceState(history.state, "", path);
  }

  /** Sets the open row and remembers what places it until it closes. Opening the row that
   * is open already leaves it in its place. */
  #setOpen(id: string | null, row: Row | null = null): void {
    if (id === null) {
      this.#openedAs = null;
    } else if (id !== this.#open || this.#openedAs === null) {
      this.#openedAs = row ?? this.#rows?.value?.rows.find((item) => item.id === id) ?? null;
    }
    this.#open = id;
  }

  /** `Open` or `Close`: the row opens, or closes, and the address says so. */
  #toggle(id: string): void {
    this.#setOpen(this.#open === id ? null : id);
    this.#panel = null;
    this.#unknown = null;
    if (this.#ended?.where !== this.#open) this.#ended = null;
    if (this.#asking?.where !== this.#open) this.#asking = null;
    this.#write();
    this.requestUpdate();
  }

  /** The filter shows `key`'s rows, or every row with null. A row open outside it closes. */
  #filterTo(key: string | null): void {
    this.#filter = key;
    this.#menu = false;
    this.#panel = null;
    this.#unknown = null;
    if (key !== null && this.#open !== null) {
      const open = this.#rows?.value?.rows.find((row) => row.id === this.#open);
      if (open?.project !== key || open.form === "module") this.#setOpen(null);
    }
    this.#write();
    this.requestUpdate();
  }

  /** An act is on its way or its job runs: every act's control is off then. */
  get #busy(): boolean {
    return this.#sending || (this.#job !== null && !this.#job.ended);
  }

  // -- acts --------------------------------------------------------------------------------

  /** A press of a row's act. One that can hurt or spend asks in place first (`#ask`);
   * slots' server's Stop and Restart read what they would end, and go plain when nothing
   * is in use; every other act is sent at once. */
  async #press(row: Row, a: RowAct): Promise<void> {
    if (this.#busy) return;
    this.#asking = null;
    if (a.name === "remove") {
      this.#ask(row, a, removeConfirm(row));
      return;
    }
    const usage = usageConfirm(row, a);
    if (usage !== null) {
      this.#ask(row, a, usage);
      return;
    }
    if (row.ends_slots && (a.body.act === "stop" || a.body.act === "restart")) {
      await this.#slotsAsk(row, a, null);
      return;
    }
    await this.#send(row, a, {});
  }

  /** Shows `confirm` for the act `a` under its row's foot, opening the row. */
  #ask(row: Row, a: RowAct, confirm: Confirm): void {
    this.#asking = { where: row.id, act: a, confirm };
    this.#told = null;
    this.#ended = null;
    if (this.#open !== row.id) {
      this.#setOpen(row.id, row);
      this.#panel = null;
      this.#unknown = null;
      this.#write();
    }
    this.requestUpdate();
  }

  /** slots' server's Stop or Restart: reads `/api/ends` now; with nothing in use the act
   * goes plain, else its warning asks in place. `refused` is the guard's sentence when
   * this is a read again after it refused the act: the warning is shown anew, or, when
   * nothing is in use now, the sentence. */
  async #slotsAsk(row: Row, a: RowAct, refused: string | null): Promise<void> {
    this.#sending = true;
    this.#told = null;
    this.#ended = null;
    this.requestUpdate();
    let ends: Ends | null = null;
    let named: ReadonlyMap<number, string> | null = null;
    try {
      const answer = api("services", `api/ends?id=${encodeURIComponent(row.id)}`);
      const reading = answer.then(({ status, data }) => (status === 200 ? parseEnds(data) : null));
      const names = this.#phone ? null : this.#slotNames(reading);
      ends = await reading;
      if (ends === null) {
        const { status, data } = await answer;
        const said = transportSaid(status, saidOf(data));
        this.#told = { where: row.id, said: { tone: "error", lines: [said.text] } };
        return;
      }
      this.#ends = { id: row.id, ends };
      named = names === null ? null : await names;
    } finally {
      this.#sending = false;
      this.requestUpdate();
    }
    const confirm = slotsConfirm(a, ends, this.#phone, named, row.title);
    if (confirm !== null) this.#ask(row, a, confirm);
    else if (refused !== null) this.#told = { where: row.id, said: { tone: "error", lines: [refused] } };
    else await this.#send(row, a, {});
  }

  /** Reads launcher and turns beside `/api/ends`, with `NAMES_WAIT_MS` for each read.
   * The warning waits for launcher when slots lists sessions and for turns when a
   * named launch in one of those slots has a session to look up. */
  async #slotNames(reading: Promise<Ends | null>): Promise<ReadonlyMap<number, string> | null> {
    if (!installed("launcher")) return null;
    const within = <V>(read: Promise<V | null>): Promise<V | null> => Promise.race([
      read.catch(() => null),
      new Promise<null>((done) => setTimeout(() => done(null), NAMES_WAIT_MS)),
    ]);
    const running = within(api("launcher", RUNNING_PATH)
      .then((answer) => (answer.status === 200 ? parseInSlots(answer.data) : null)));
    const sessions = installed("turns")
      ? within(api("turns", SESSIONS_PATH).then((answer) => (answer.status === 200 ? parseTurns(answer.data) : null)))
      : Promise.resolve(null);
    const ends = await reading.catch(() => null);
    if (ends === null || !ends.sessions?.length || inUse(ends) === null) return null;
    const inSlots = await running;
    if (inSlots === null) return null;
    const hasSessionClaim = ends.sessions.some(({ slot }) => {
      const launch = inSlots.get(slot);
      return launch !== undefined && launch.harness !== null && launch.session !== null;
    });
    const turns = hasSessionClaim ? await sessions : null;
    return slotNames(inSlots, turns, this.#when());
  }

  /** Sends the act `a` as a plain `/api/act` with a new job key and what its confirm
   * showed, then follows its job to its end. */
  async #send(row: Row, a: RowAct, sends: Sends): Promise<void> {
    if (this.#busy) return;
    this.#asking = null;
    this.#sending = true;
    this.#told = null;
    this.#ended = null;
    this.requestUpdate();
    let refused: string | null = null;
    try {
      const answer = await api("services", "api/act", { ...a.body, ...sends, job: mintJob() });
      const status = answer.status === 202 ? (answer.data as { status?: unknown } | null)?.status : undefined;
      if (status !== undefined) {
        this.#follow(status, `${a.label} ${serviceName(row)}`, row.id, a);
        return;
      }
      const said = transportSaid(answer.status, saidOf(answer.data));
      if (answer.status === 422 && row.ends_slots && (a.body.act === "stop" || a.body.act === "restart")) {
        refused = said.text;
      } else {
        this.#told = { where: row.id, said: { tone: said.reread ? "warn" : "error", lines: [said.text] } };
        if (said.reread) void this.#rows?.refresh();
      }
    } finally {
      this.#sending = false;
      this.requestUpdate();
    }
    // The guard refused it: what runs in the slots changed since the user was shown it.
    if (refused !== null) await this.#slotsAsk(row, a, refused);
  }

  /** A press on the phone: the act goes through the shell's sheet to its kept confirmed
   * route, the sheet saying what the desk's confirm says without its redacted words.
   * slots' server's Stop and Restart read what they would end first, and the sheet gives
   * the count and sends it; when the guard refuses one, the slots are read again and the
   * sheet asks anew with its sentence. */
  async #phonePress(row: Row, a: RowAct): Promise<void> {
    if (this.#busy) return;
    const slots = row.ends_slots && (a.body.act === "stop" || a.body.act === "restart");
    this.#sending = true;
    this.#told = null;
    this.#ended = null;
    this.requestUpdate();
    try {
      let refused: string | null = null;
      for (;;) {
        let ends: Ends | null = null;
        if (slots) {
          const answer = await api("services", `api/ends?id=${encodeURIComponent(row.id)}`);
          ends = answer.status === 200 ? parseEnds(answer.data) : null;
          if (ends === null) {
            const said = transportSaid(answer.status, saidOf(answer.data));
            this.#told = { where: row.id, said: { tone: "error", lines: [said.text] } };
            return;
          }
          this.#ends = { id: row.id, ends };
          this.requestUpdate();
        }
        const route = phoneRoute(a, ends !== null ? slotsConfirm(a, ends, true)?.sends ?? {} : {});
        const sheet = phoneSheet(row, a, ends);
        const outcome = await confirm("services", route.path, route.body, refused !== null ? [refused, ...sheet] : sheet);
        if (outcome.outcome === "accepted") {
          this.#follow(outcome.status, `${a.label} ${serviceName(row)}`, row.id, a);
          return;
        }
        if (slots && outcome.outcome === "refused" && outcome.code === 422) {
          refused = outcome.text;
          continue;
        }
        // Nothing was sent on cancelled and desk, and confirm() has already shown where to
        // take a desk act.
        const said = outcomeSaid(outcome);
        if (said !== null) this.#told = { where: row.id, said };
        if (outcome.outcome === "unknown") void this.#rows?.refresh();
        return;
      }
    } finally {
      this.#sending = false;
      this.requestUpdate();
    }
  }

  /** The panel's `Add service` or `Adopt unit`: posts its body to `/api/add` and follows
   * the job, or says what the form still needs. */
  async #add(built: Built): Promise<void> {
    if (this.#busy) return;
    if ("missing" in built) {
      this.#told = { where: ADD, said: { tone: "error", lines: [built.missing] } };
      this.requestUpdate();
      return;
    }
    this.#sending = true;
    this.#told = null;
    this.requestUpdate();
    const label = `${built.body.unit !== undefined ? "Adopt" : "Add"} ${String(built.body.name)}`;
    try {
      const answer = await api("services", "api/add", built.body);
      const status = answer.status === 202 ? (answer.data as { status?: unknown } | null)?.status : undefined;
      if (status !== undefined) {
        this.#follow(status, label, ADD);
        return;
      }
      this.#told = { where: ADD, said: addRefused(answer.status, saidOf(answer.data)) };
      if (answer.status === 0 || answer.status >= 500) void this.#rows?.refresh();
    } finally {
      this.#sending = false;
      this.requestUpdate();
    }
  }

  /** Follows the job at the status link `status` until it ends. */
  #follow(status: unknown, label: string, where: string, act: RowAct | null = null): void {
    this.#job?.feed.close();
    clearTimeout(this.#jobTimer);
    const path = statusPathOf(status);
    if (path === null) {
      this.#job = null;
      this.#told = { where, said: { tone: "warn", lines: [
        `${label}: services' page server took it but gave no status link to read; the list has been read again.`] } };
      void this.#rows?.refresh();
      return;
    }
    const job: Job = { feed: new Feed<Status>(() => api("services", path), parseStatus, () => this.#jobRead(job)),
                       label, where, fails: 0, ended: false, act };
    this.#job = job;
    if (act === null) this.#told = { where, said: { tone: "muted", lines: [`${label}: sent…`] } };
    void job.feed.refresh();
  }

  /** A row's act ended: `done` leaves the row to show its new state; one that didn't hold
   * keeps the row open with what it came to; one whose end can't be read may have been
   * done, and the rows are read again. */
  #pressEnded(job: Job, a: RowAct, status: Status | null): void {
    const said = jobSaid(a, status?.state ?? "unknown");
    this.#readAgain(job.where);
    // A Restart of ui's shell that didn't fail or get refused reloads the page once the
    // shell answers again.
    if (job.where === SHELL && a.body.act === "restart" && status?.state !== "failed" && status?.state !== "refused") {
      this.#reloadWhenBack(Date.now() + RELOAD_FOR_MS);
    }
    if (status?.state === "done" && a.name === "approve" && this.#rows?.value?.rows
      .find((one) => one.id === job.where)?.flag === false) {
      this.#told = { where: job.where, said: { tone: "muted", lines: [APPROVED_OFF] } };
    }
    if (said !== null) {
      this.#ended = { where: job.where, heavy: said.heavy,
                      lines: (status?.lines ?? []).filter((line): line is string => line !== null),
                      again: said.again !== null ? { label: said.again, act: a } : null };
      if (this.#open !== job.where) {
        this.#setOpen(job.where);
        this.#panel = null;
        this.#write();
      }
    }
    void this.#rows?.refresh();
  }

  /** After a Restart of ui's shell: reads the rows once a second until the shell answers,
   * then reloads the document; it gives up after `RELOAD_FOR_MS`. */
  #reloadWhenBack(until: number): void {
    clearTimeout(this.#reloadTimer);
    this.#reloadTimer = setTimeout(async () => {
      if (!this.isConnected) return;
      const answer = await api("services", "api/rows");
      if (answer.status === 200) location.reload();
      else if (Date.now() < until) this.#reloadWhenBack(until);
    }, RELOAD_POLL_MS);
  }

  /** After an act on the opened row, its own reads are read again. */
  #readAgain(where: string): void {
    const reads = this.#reads;
    if (reads === null || reads.id !== where) return;
    void reads.one.refresh();
    void reads.ends?.refresh();
  }

  #jobRead(job: Job): void {
    if (job !== this.#job || job.ended) return;
    const feed = job.feed;
    job.fails = feed.failure !== null ? job.fails + 1 : 0;
    const value = feed.failure === null ? feed.value : null;
    if (job.act !== null && ((value !== null && value.state !== "running") || feed.gone || job.fails >= JOB_TRIES)) {
      job.ended = true;
      this.#pressEnded(job, job.act, value !== null && value.state !== "running" ? value : null);
    } else if (value !== null && value.state !== "running") {
      job.ended = true;
      this.#told = { where: job.where, said: statusSaid(job.label, value) };
      this.#readAgain(job.where);
      // A done add leaves the panel open with what it came to, its form empty again.
      if (value.state === "done" && job.where === ADD) this.#panelKey += 1;
      void this.#rows?.refresh();
    } else if (feed.gone || job.fails >= JOB_TRIES) {
      job.ended = true;
      this.#told = { where: job.where, said: statusLost(job.label, feed.failure) };
      void this.#rows?.refresh();
    } else {
      if (value !== null && job.act === null) this.#told = { where: job.where, said: statusSaid(job.label, value) };
      this.#jobTimer = setTimeout(() => { void feed.refresh(); }, JOB_POLL_MS);
    }
    this.requestUpdate();
  }

  // -- rendering ---------------------------------------------------------------------------

  #setLog(id: string | null): void {
    if (id === this.#logId) return;
    this.#fullLog?.one.close();
    this.#fullLog?.stop();
    this.#fullLog = null;
    this.#logId = id;
    this.#paintedLog = null;
    this.#logScrollTop = null;
    if (id === null || this.#phone) return;
    const one = new Feed(() => api("services", `api/row?id=${encodeURIComponent(id)}`),
                         parseOne, () => this.requestUpdate());
    const stop = followLog(id, (value) => {
      if (this.#fullLog?.id === id) {
        this.#fullLog.value = value;
        this.requestUpdate();
      }
    });
    this.#fullLog = { id, one, stop, value: null };
    void one.refresh();
  }

  #logScroller(): HTMLElement | null {
    return this.renderRoot.querySelector<HTMLElement>(".log-scroll");
  }

  /** Follow new output at the bottom. Above it, keep the first visible line in place
   * when older lines roll out of the tail. */
  #saveLogScroll(): void {
    const before = this.#paintedLog;
    const after = this.#fullLog?.value?.lines ?? null;
    this.#paintedLog = after;
    const log = this.#logScroller();
    if (before === null || after === null || log === null
        || log.scrollHeight - log.clientHeight - log.scrollTop <= 1) {
      this.#logScrollTop = null;
      return;
    }
    const dropped = before === after ? 0 : droppedLines(before, after);
    const height = Array.from(log.children).slice(0, dropped)
      .reduce((sum, line) => sum + line.getBoundingClientRect().height, 0);
    this.#logScrollTop = Math.max(0, log.scrollTop - height);
  }

  #logView(id: string) {
    const full = this.#fullLog;
    const value = full?.value;
    const name = id.startsWith("services/") ? id.slice("services/".length) : id;
    const command = full?.one.value?.log;
    const back = this.#link({ text: "Back to the service", module: "services", route: `row/${rowRoute(id)}` },
                            "log-back", "log-back");
    return html`<section class="moxi-page log-view">
      ${back}
      <h1>Log for ${name}</h1>
      ${this.#phone ? html`<p>The log is read at the desk.</p>` : html`
        ${value?.lines.length ? html`<div class="log-scroll" role="region" aria-label="Log lines" tabindex="0">${logLines(value.lines)}</div>` : nothing}
        ${value?.problem ? html`<p>${value.problem}</p>` : nothing}
        ${command ? html`<div class="det">${this.#line({ label: "Log", text: null, mono: command, copy: true })}</div>` : nothing}
      `}
    </section>`;
  }

  /** What the list and the opened row word their times against: now, ui's shared
   * formatter in the shown zone and clock, and whether that is the machine's zone. */
  #when(): When {
    return { now: Date.now() / 1000, times, inMachineZone: this.#rows?.value?.in_machine_zone ?? true };
  }

  render() {
    if (this.#logId !== null) return keyed(this.#logId, this.#logView(this.#logId));
    const rows = this.#rows;
    if (rows === null) return nothing;
    const when = this.#when();
    const state = pageState(rows, this.#waited.waitedMs(), this.#phone, when);
    const notice = noticeOf(state);
    if (state.state === "gone") {
      return html`<section class="moxi-page" data-part="list" data-state="gone">
        ${this.#header(null, false)}
        ${notice !== null ? html`<div class="notice-wrap"><moxi-ui-notice kind="failure" summary=${notice.summary}
          data-line="gone"></moxi-ui-notice></div>` : nothing}
      </section>`;
    }
    const told = this.#told;
    const value = rows.value;
    const all = state.rows && value !== null ? value.rows : null;
    const projects = installed("projects");
    const filter = all !== null && this.#filter !== null ? filtered(all, this.#filter) : null;
    const base = filter !== null ? filter.rows : all;
    // A key no row of the user's carries keeps the filter, with an empty state in place of
    // the table.
    const none = filter !== null && filter.rows.length === 0;
    const quiet = state.state === "unread";
    const summary = base !== null && !none ? headerOf(base, value!.at, when, { quiet }) : null;
    const tiles = base !== null && !none ? tilesOf(base, when).tiles : null;
    const narrowed = base !== null && !none ? narrowRows(base, this.#kind, this.#query) : null;
    const shape = narrowed !== null
      ? listShape(narrowed, value!.at, projects, when, { quiet, open: this.#openedAs }) : null;
    const baseHis = base !== null && base.some((row) => row.form !== "module");
    const ids = new Set((value?.rows ?? []).map((row) => row.id));
    const loose = told !== null && told.where !== ADD && (told.where === null || !ids.has(told.where)) ? told.said : null;
    const add = state.acts && !this.#phone;
    return html`<section class="moxi-page" data-part="list" data-state=${state.state}>
        ${this.#header(summary, add)}
        ${loose !== null ? this.#saidPart(loose) : nothing}
        ${state.state === "loading" && state.line !== null
          ? html`<p class="state dim" data-line="loading" role="status">${state.line}</p>` : nothing}
        ${notice !== null ? html`<div class="notice-wrap"><moxi-ui-notice kind="failure" summary=${notice.summary}
          cause=${notice.cause ?? nothing} data-line=${notice.state}></moxi-ui-notice></div>` : nothing}
        ${tiles !== null ? this.#tiles(tiles) : nothing}
        ${all !== null ? this.#toolbar(all, base ?? all, filter?.shown ?? null, state.acts) : nothing}
        ${shape !== null ? this.#list(shape, state, baseHis, (base?.length ?? 0) > 0) : nothing}
        ${none ? html`<moxi-ui-empty icon="service" line=${noServiceBelongs(this.#filter!)}
          data-line="no-service"></moxi-ui-empty>` : nothing}
        ${this.#unknown !== null && state.acts ? html`<p class="foot" data-line="unknown">${this.#unknown}</p>` : nothing}
        ${value !== null && state.rows ? problemLines(value).map((line) => html`<p class="foot" data-line="module-problem">${line}</p>`)
          : nothing}
      </section>
      ${this.#panelPart(state.acts)}`;
  }

  /** The header: `Services`, its summary line once read, and `Add a service` at the right
   * (at the desk only). */
  #header(summary: HeaderSummary | null, add: boolean) {
    return html`<header class="moxi-header">
      <div>
        <h1 class="moxi-title">${TITLE}</h1>
        ${summary !== null ? html`<p class="moxi-summary" data-line="summary">${summary.mark !== null
          ? html`<moxi-ui-mark plain state=${summary.mark}></moxi-ui-mark>` : nothing}${summary.lead !== null
          ? html`<span data-line="sentence">${summary.down > 0
            ? html`<b>${summary.down}</b> ${summary.down === 1 ? "is down." : "are down."}`
            : html`<b>${summary.lead}</b>`}</span> · ` : nothing}<span data-line="count"><b>${summary.total}</b> ${
            summary.total === 1 ? "service" : "services"}</span>${summary.untold > 0
          ? html` · <span data-line="untold"><b>${summary.untold}</b> can't tell</span>` : nothing}${summary.more !== null
          ? html` · <span data-line="sentence-more">${summary.more}</span>` : nothing}${summary.read !== null
          ? html` · <span data-line="read">${wholeTimes(summary.read)}</span>` : nothing}</p>` : nothing}
      </div>
      ${add ? html`<div class="moxi-header-acts"><button type="button" class="moxi-button" data-action="add"
        @click=${() => this.#toAdd()}><moxi-ui-icon name="add"></moxi-ui-icon>${ADD_A_SERVICE}</button></div>`
        : nothing}
    </header>`;
  }

  /** Four tiles: Running, On schedule, Off, Down. */
  #tiles(tiles: readonly TileView[]) {
    return html`<div class="tiles" data-part="tiles">${tiles.map((tile) => html`<div class="moxi-tile"
      data-tile=${tile.key}><div class="moxi-label tile-head"><moxi-ui-mark plain state=${tile.mark}></moxi-ui-mark>${
      tile.label}</div><span class="moxi-figure" data-line="tile-count">${tile.n}</span><div class="tile-sub">${
      tile.sub}</div></div>`)}</div>`;
  }

  /** Toolbar: find field, All / Daemons / Timers switch, and the project filter when active. */
  #toolbar(all: readonly Row[], base: readonly Row[], shown: string | null, acts: boolean) {
    const kc = kindCounts(base);
    return html`<div class="moxi-toolbar" data-part="toolbar">
      <div class="find-box">
        <moxi-ui-icon name="find"></moxi-ui-icon>
        <input type="search" data-action="find" aria-label="Find a service"
          placeholder="Find a service" .value=${this.#query}
          @input=${(event: Event) => { this.#query = (event.target as HTMLInputElement).value; this.requestUpdate(); }}>
        ${this.#phone ? nothing : html`<kbd class="key-hint" aria-hidden="true">/</kbd>`}
      </div>
      <moxi-ui-switch class="kind-switch" value=${this.#kind} label="Filter by kind" data-part="kind-filter"
        @moxi-switch-change=${(event: CustomEvent<{ value: string }>) => {
          const next = event.detail.value;
          if (next === "all" || next === "daemon" || next === "timer") {
            this.#kind = next;
            this.requestUpdate();
          }
        }}>
        <moxi-ui-segment value="all">All<span class="seg-n">${kc.all}</span></moxi-ui-segment>
        <moxi-ui-segment value="daemon">Daemons<span class="seg-n">${kc.daemon}</span></moxi-ui-segment>
        <moxi-ui-segment value="timer">Timers<span class="seg-n">${kc.timer}</span></moxi-ui-segment>
      </moxi-ui-switch>
      ${shown !== null ? this.#filterLine(all, shown, acts) : nothing}
    </div>`;
  }

  /** `Project <key> ▾`, its menu of the projects the user's rows name, `<n> of <m> services`
   * and `Show all`. */
  #filterLine(rows: readonly Row[], shown: string, acts: boolean) {
    const key = this.#filter!;
    return html`<div class="filt" data-part="filter"><span class="pick"><span class="k">${PROJECT}</span><button
        type="button" class="moxi-button moxi-small" data-action="pick" aria-haspopup="menu"
        aria-expanded=${this.#menu ? "true" : "false"} ?disabled=${!acts}
        @click=${() => { this.#menu = !this.#menu; this.requestUpdate(); }}><span
        data-line="project">${key}</span><span class="v" aria-hidden="true">▾</span></button>
      ${this.#menu && acts ? html`<div class="menu" role="menu">${projectKeys(rows).map((k) => html`<button type="button"
        role="menuitem" aria-current=${k === key ? "true" : "false"} @click=${() => this.#filterTo(k)}>${k}</button>`)}</div>`
        : nothing}</span>
      <span class="n"><span data-line="shown">${shown}</span><span class="sep">·</span><button type="button"
        class="moxi-button moxi-small moxi-quiet" data-action="show-all" ?disabled=${!acts}
        @click=${() => this.#filterTo(null)}>${SHOW_ALL}</button></span></div>`;
  }

  #saidPart(said: Said) {
    return html`<div class="said ${said.tone}" data-line="said" data-tone=${said.tone} role="status">
      ${said.lines.map((line) => html`<p>${line}</p>`)}</div>`;
  }

  /** The list: when no row is the operator's (and no project filter), `Yours` draws
   * `<moxi-ui-empty>`; then one boxed table with heading rows for risen rows and each
   * group. */
  #list(shape: ListShape, state: PageState, baseHis: boolean, hasBase: boolean) {
    const acts = state.acts;
    const add = acts && !this.#phone;
    const row = (item: RowView) => this.#row(item, acts);
    const hasShown = shape.risen.length > 0 || shape.groups.length > 0;
    const narrowing = this.#query.trim() !== "" || this.#kind !== "all";
    return html`<div class="grps ${state.dim ? "dim" : ""}">
      ${!baseHis && this.#filter === null && !narrowing ? html`<section class="moxi-section" data-part="group"
        data-group="yours" data-project="">
        <div class="moxi-section-head"><h2><moxi-ui-icon name="service"></moxi-ui-icon><span
          data-line="group">${YOURS}</span></h2></div>
        <moxi-ui-empty icon="service" line=${NOTHING_ADDED} detail=${WHAT_A_SERVICE_IS} data-line="what">${add
          ? html`<button type="button" slot="act" class="moxi-button" data-action="add"
            @click=${() => this.#toAdd()}><moxi-ui-icon name="add"></moxi-ui-icon>${ADD_A_SERVICE}</button>`
          : nothing}</moxi-ui-empty>
      </section>` : nothing}
      ${!hasShown && hasBase ? html`<moxi-ui-empty icon="find" line="No matching services"
        detail="Try another search or switch back to All." data-line="no-match"></moxi-ui-empty>`
        : !hasShown ? nothing : html`<div class="moxi-box"><div class="moxi-table services-table" role="table"
          aria-label=${TITLE}>
          <div class="moxi-labels" role="row">${COLUMNS.map((column) => html`<div role="columnheader"
            class="c-${column.key}">${column.label !== "" ? column.label
            : html`<span class="moxi-visually-hidden">${ACT_LABEL}</span>`}</div>`)}<div role="columnheader"><span
            class="moxi-visually-hidden">${OPEN_LABEL}</span></div></div>
          ${shape.risen.length > 0 ? html`<div role="rowgroup" data-part="first">
            <div class="moxi-group" role="row"><div role="cell"><moxi-ui-icon name="problem"></moxi-ui-icon><span
              data-line="group">${NEEDS_ATTENTION}</span><span class="moxi-chip moxi-count">${shape.risen.length}</span></div></div>
            ${repeat(shape.risen, (item) => item.row.id, row)}
          </div>` : nothing}
          ${repeat(shape.groups, ({ group }) => `${group.moxi ? "moxi" : "yours"}:${group.project ?? group.label}`, ({ group, rows }) => html`
            <div role="rowgroup" data-part="group" data-group=${group.moxi ? "moxi" : group.project !== null ? "project" : "yours"}
              data-project=${group.project ?? ""}>
              <div class="moxi-group" role="row"><div role="cell"><moxi-ui-icon
                name=${group.project !== null ? "project" : "service"}></moxi-ui-icon><span
                data-line="group">${group.label}</span><span class="moxi-chip moxi-count">${rows.length}</span></div></div>
              ${repeat(rows, (item) => item.row.id, row)}
            </div>`)}
        </div></div>`}
    </div>`;
  }

  /** One row in the table: Service (mark and name), What it does, Kind, State, Act and the
   * row element's chevron; a risen row's sentence is its `note` problem line. */
  #row(item: RowView, acts: boolean) {
    const row = item.row;
    const told = this.#told?.where === row.id ? this.#told.said : null;
    // While its act's job runs, the row's fact says what is being done.
    const job = this.#job;
    const doing = job !== null && !job.ended && job.where === row.id && job.act !== null ? runningFact(job.act) : null;
    const fact = doing ?? item.fact;
    // The chevron on the phone only where it runs acts.
    const opens = acts && (!this.#phone || gatewayActs());
    const open = opens && this.#open === row.id;
    // The closed row's one act; on the phone only where it runs acts.
    const closed = acts && !open ? this.#actsOf(row).closed : null;
    const stateCls = doing !== null ? "" : item.weight === "heavy" || item.need ? "moxi-need"
      : item.weight === "text" ? "st-text" : "";
    const held = this.#phone ? null : this.#launches;
    const launch = held === null ? null
      : closedLaunch(row, held.launches, held.costs, installed("sessions"));
    return html`<moxi-ui-row class="item" layout="table" name=${item.name} note=${item.line ?? nothing}
        ?toggles=${opens} ?open=${open} data-id=${row.id} data-cause=${row.verdict.cause ?? ""}
        data-verdict=${row.verdict.state} data-weight=${item.weight} data-kind=${row.kind}
        data-open=${open ? "true" : "false"} data-approval=${row.approval?.state ?? nothing}
        @moxi-row-toggle=${() => this.#toggle(row.id)}>
      <div slot="cell" role="cell" class="c-service"><span class="moxi-state"><moxi-ui-mark plain
        state=${item.mark}></moxi-ui-mark><span class=${item.need ? "moxi-need" : ""}
        data-line="name">${item.name}</span></span></div>
      <div slot="cell" role="cell" class="c-what" data-label="What it does">${item.what ?? ""}</div>
      <div slot="cell" role="cell" class="c-kind" data-label="Kind">${item.kind}</div>
      <div slot="cell" role="cell" class="c-state" data-label="State"><span class=${stateCls}
        data-line="fact">${wholeTimes(fact)}</span>${launch === null ? nothing
        : html`<span class="launch" data-line="launch">${launch.lead} ${launch.link !== null
          ? this.#link(launch.link, "session-link") : launch.name}${launch.cost}</span>`}</div>
      <div slot="cell" role="cell" class="c-act">${closed !== null ? this.#button(row, closed, "closed") : nothing}</div>
      ${open ? html`${this.#openedPart(row)}${told !== null ? this.#saidPart(told) : nothing}` : nothing}
    </moxi-ui-row>${!open && told !== null ? html`<div class="wide" role="row" data-said=${row.id}><div role="cell">${
      this.#saidPart(told)}</div></div>` : nothing}`;
  }

  /** The opened row's lines, each only when its fact is there, then, once its own reads
   * have answered, its foot and its module's links. */
  #openedPart(row: Row) {
    const reads = this.#reads?.id === row.id ? this.#reads : null;
    const answered = reads !== null && !reads.one.loading && !(reads.ends?.loading ?? false);
    const log = reads?.log?.value?.lines ?? [];
    const held = this.#phone ? null : this.#launches;
    const opened: Opened = {
      hasLog: log.length > 0,
      phone: this.#phone, usage: installed("usage"),
      sessions: installed("sessions"),
      launches: held?.launches ?? null,
      modulePage: components(row.module).some((item) => item.name === "page") ? row.module : null,
    };
    const lines = openedLines(row, reads?.one.value ?? null, reads?.ends?.value ?? null, this.#when(), opened);
    const links = footLinks(row, opened);
    const ended = this.#ended?.where === row.id ? this.#ended : null;
    const preview = opened.hasLog ? html`<div class="log-preview" aria-label="Recent log lines">${logLines(log, { preview: true })}
      ${this.#link({ text: "Open the full log", module: "services", route: `log/${rowRoute(row.id)}` }, "full-log")}
    </div>` : nothing;
    return html`<div class="det" data-part="opened">
      ${lines.map((line) => line.label === "Details" ? this.#details(line)
        : line.label === "State" && ended !== null ? html`${this.#line(line)}${this.#endedPart(row, ended)}`
        : this.#line(line, line.label === "Log" ? preview : nothing))}
      ${answered ? this.#approvePart(row, reads.one.value?.approve ?? null, reads.one.value?.put_back ?? null) : nothing}
      ${answered ? this.#restartedPart(reads.one.value?.restarted ?? null) : nothing}
      ${answered ? this.#foot(row) : nothing}
      ${this.#asking?.where === row.id && !this.#phone ? this.#confirmPart(row, this.#asking) : nothing}
      ${answered && links.length ? html`<div class="links" data-part="links">${links.map((link) =>
        this.#link(link, "module-link"))}</div>` : nothing}
    </div>`;
  }

  /** The acts a row offers here: the desk's, or on the phone those it runs, none with its
   * acts off. */
  #actsOf(row: Row): { closed: RowAct | null; foot: RowAct[] } {
    return this.#phone ? phoneActs(row, gatewayActs()) : actsOf(row);
  }

  /** A row's act as a button: `closed` in the closed row's Act cell, `foot` under its lines. */
  #button(row: Row, a: RowAct, where: "closed" | "foot", label = a.label) {
    const warn = this.#warns(row, a);
    const cls = where === "closed" ? `moxi-button moxi-small${warn ? " w" : ""}`
      : `act ${warn ? "w" : PLAIN_ACTS.has(a.name) && !a.tucked ? "" : "d"}`;
    return html`<button type="button" class=${cls} data-action=${a.name}
      data-warn=${warn ? "true" : nothing} ?disabled=${this.#busy} aria-label=${`${label} ${serviceName(row)}`}
      @click=${() => void (this.#phone ? this.#phonePress(row, a) : this.#press(row, a))}>${label}</button>`;
  }

  /** slots' server's Stop and Restart are in the warning colour while its last read found
   * something in use or couldn't read. */
  #warns(row: Row, a: RowAct): boolean {
    if (!row.ends_slots || (a.body.act !== "stop" && a.body.act !== "restart")) return false;
    return this.#ends?.id === row.id && warned(this.#ends.ends);
  }

  /** An act's confirm in place: its question, its lines, a command with `Copy`, and the
   * button that goes beside the one that keeps. */
  #confirmPart(row: Row, asking: Asking) {
    const { confirm, act } = asking;
    const keep = (): void => {
      this.#asking = null;
      this.requestUpdate();
    };
    return html`<div class="cf ${confirm.warn ? "w" : ""}" data-part="confirm" data-act=${act.name}
        data-warn=${confirm.warn ? "true" : "false"} role="group" aria-label=${confirm.ask}>
      <p class="q" data-line="ask">${confirm.ask}</p>
      ${confirm.lines.map((line) => html`<div class="r" data-line=${line.label ?? "note"}><span class="k">${line.label ?? ""}</span>
        <div class="f"><p class=${line.label === null ? "d" : ""}>${line.text}</p></div></div>`)}
      ${confirm.command !== null ? this.#line({ label: "", text: null, mono: confirm.command, copy: true }) : nothing}
      <div class="btns"><button type="button" class="btn ${confirm.warn ? "wn" : ""}" data-action="go" ?disabled=${this.#busy}
          @click=${() => void this.#send(row, act, confirm.sends)}>${confirm.go}</button>
        <button type="button" class="lnk" data-action="keep" @click=${keep}>${confirm.keep}</button></div>
    </div>`;
  }

  /** The opened row's approval part, once its read has answered: the block a press
   * approves, whole, with its code, then what Put it back changes, then Approve, Decline
   * and Put it back (on the phone only where it runs acts); or why there is no Approve. */
  #approvePart(row: Row, approve: Approve | null, putBack: PutBack | null) {
    const shown = approving(row, approve);
    const back = puttingBack(row, putBack);
    if (shown === null && back === null) return nothing;
    const acts = this.#phone && !gatewayActs() ? [] : [...approvalActs(row, approve), ...putBackActs(row, putBack)];
    return html`<div class="ap" data-part="approve">${shown === null ? nothing : html`
      ${shown.block !== null ? html`<div class="r" data-line="Asked"><span class="k">Asked</span><div class="f">
        <pre class="blk" data-line="block">${shown.block.join("\n")}</pre>${shown.code !== null
          ? html`<p class="d" data-line="code">Code ${shown.code}</p>` : nothing}</div></div>` : nothing}
      ${shown.note !== null ? html`<div class="r" data-line="approve-note"><span class="k"></span><div class="f">
        <p class="d" data-line="note">${shown.note}</p></div></div>` : nothing}
      ${shown.command !== null ? this.#line({ label: "", text: null, mono: shown.command, copy: true }) : nothing}`}
      ${back !== null ? html`<div class="r" data-part="put-back"><span class="k">Put back</span><div class="f">
        <p class="d" data-line="put-back-ask">${PUT_BACK_ASK}</p>
        ${back.files.map((file) => html`<div data-line="put-back-file" data-file=${file.file}>
          <p><code data-line="path">${file.file}</code></p>
          ${file.goes.map((line) => html`<p data-line="goes" data-approved=${line.approved ? "true" : "false"}>goes:
            <code>${line.text}</code>${line.approved ? html`<span class="d" data-line="you-approved"> · ${YOU_APPROVED}</span>`
              : nothing}</p>`)}
          ${file.back.map((line) => html`<p class="d" data-line="back">comes back: <code>${line}</code></p>`)}
        </div>`)}
        ${back.notes.map((note) => html`<p class="d" data-line="put-back-note">${note}</p>`)}
      </div></div>` : nothing}
      ${acts.length ? html`<div class="foot" data-part="approve-acts">${acts.map((a) => this.#button(row, a, "foot"))}</div>`
        : nothing}
    </div>`;
  }

  /** How a launchd daemon's last detached restart went: dim when it loaded the plist
   * again; else what it said. It stands just above the foot, whose Restart tries again. */
  #restartedPart(restarted: Restarted | null) {
    if (restarted === null) return nothing;
    return html`<div class="r" data-line="restarted" data-ok=${restarted.ok ? "true" : "false"}>
      <span class="k">Restarted</span><div class="f"><p class=${restarted.ok ? "d" : ""}>${restarted.line}</p></div></div>`;
  }

  /** The opened row's foot: its acts, the word for the user's daemon beside Stop, and the
   * tucked acts. */
  #foot(row: Row) {
    const foot = this.#actsOf(row).foot;
    if (!foot.length) return nothing;
    const lasts = row.form !== "module" && row.kind === "daemon" && foot.some((a) => a.name === "stop");
    const reloads = row.id === SHELL && foot.some((a) => a.name === "restart");
    return html`<div class="foot" data-part="foot">${foot.map((a) => this.#button(row, a, "foot"))}${lasts
      ? html`<span class="d note" data-line="stop-lasts">${STOP_LASTS}</span>` : nothing}${reloads
      ? html`<span class="d note" data-line="shell-restart">${SHELL_RESTART}</span>` : nothing}</div>`;
  }

  /** In `State`, what a row's act that didn't hold came to, and the act again. */
  #endedPart(row: Row, ended: Ended) {
    return html`<div class="r" data-line="ended"><span class="k"></span><div class="f">
      <p><b data-line="heavy">${ended.heavy}</b></p>
      ${ended.lines.map((line) => html`<p class="d" data-line="job-line">${line}</p>`)}
      ${ended.again !== null ? html`<p>${this.#button(row, ended.again.act, "foot", ended.again.label)}</p>` : nothing}
    </div></div>`;
  }

  /** One labelled line: its text, or its command in mono with `Copy`, then dim words and
   * a link at the right; a command under text goes on its own line; then its more lines. */
  #line(line: Line, before: ReturnType<typeof html> | typeof nothing = nothing) {
    const mono = line.mono ?? null;
    const code = mono === null ? nothing : html`<span class="code"><code data-line="mono">${mono}</code>${line.copy
      ? html`<button type="button" class="copy" data-action="copy" aria-label=${`Copy ${mono}`}
        @click=${() => void this.#copy(mono)}>${this.#copied === mono ? "Copied" : "Copy"}</button>` : nothing}</span>`;
    const first = line.text !== null;
    const runs = line.label === "Last runs";
    return html`<div class="r" data-line=${line.label}><span class="k">${line.label}</span><div class="f">
        ${before}
        ${before !== nothing && mono === null ? nothing : html`<p>${first ? html`<span data-line="text">${line.text}</span>` : code}${line.dim
          ? html`<span class="d" data-line="dim"> · ${line.dim}</span>` : nothing}${line.link
          ? html` <span class="d">·</span> ${this.#link(line.link, "line-link")}` : nothing}</p>`}
        ${first && mono !== null ? html`<p>${code}</p>` : nothing}
        ${(line.more ?? []).map((more) => this.#moreLine(more, runs))}
      </div></div>`;
  }

  /** `Details`, folded: the supervisor's words, the verdict's, the row's ids. */
  #details(line: Line) {
    return html`<details class="r" data-line="Details"><summary class="k">${line.label}</summary><div class="f">${
      (line.more ?? []).map((more) => this.#moreLine(more, false))}</div></details>`;
  }

  /** One line under a label. A run's session is a link when the list read named its page. */
  #moreLine(more: MoreLine, runs: boolean) {
    if (typeof more === "string") return html`<p class=${runs ? "" : "d"} data-line="more">${more}</p>`;
    const name = more.link !== null ? this.#link(more.link, "session-link") : more.name;
    return html`<p data-line="more">${more.text} · ${name}${more.tail}</p>`;
  }

  /** A link to another page in the shell. */
  #link(link: { text: string; module: string; route: string }, action: string, style = "") {
    return html`<a href=${`/m/${link.module}/${link.route}`} data-action=${action} class=${style || nothing}
      @click=${(event: MouseEvent) => {
        if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        navigate(link.module, link.route);
      }}>${link.text}</a>`;
  }

  /** `Add a service`: the panel opens on its way for a command, and the address says so. */
  #toAdd(): void {
    this.#panel = "add";
    this.#setOpen(null);
    this.#unknown = null;
    this.#menu = false;
    if (this.#told?.where === ADD) this.#told = null;
    this.#write();
    this.requestUpdate();
  }

  /** The panel, while the address says `add` or `adopt`; it lies hidden while the page
   * offers no acts. A fresh one, its form empty, once an add is done. */
  #panelPart(acts: boolean) {
    const way = this.#panel;
    if (way === null || this.#phone) return nothing;
    const told = this.#told?.where === ADD ? this.#told.said : null;
    const projects = this.#projects;
    return keyed(this.#panelKey, html`<moxi-services-panel way=${way} ?busy=${this.#busy} .said=${told}
      .projects=${projects === null ? null : { value: projects.value, failure: projects.failure?.why ?? null }}
      .withProjects=${installed("projects")} .inMachineZone=${this.#rows?.value?.in_machine_zone ?? true} ?hidden=${!acts}
      @moxi-services-panel-close=${() => this.#closePanel()}
      @moxi-services-panel-way=${(event: CustomEvent<Way>) => this.#pickWay(event.detail)}
      @moxi-services-panel-send=${(event: CustomEvent<Built>) => void this.#add(event.detail)}></moxi-services-panel>`);
  }

  /** The panel's other way: the address says it. */
  #pickWay(way: Way): void {
    this.#panel = way;
    if (this.#told?.where === ADD) this.#told = null;
    this.#write();
    this.requestUpdate();
  }

  /** The panel's `Close`, `Cancel` or Escape: nothing is open, the focus back on `Add a
   * service`. */
  #closePanel(): void {
    this.#panel = null;
    if (this.#told?.where === ADD) this.#told = null;
    this.#write();
    this.requestUpdate();
    void this.updateComplete.then(() => this.renderRoot.querySelector<HTMLElement>('[data-action="add"]')?.focus());
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, ServicesPage);
