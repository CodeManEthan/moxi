// <moxi-projects-page route="...">: projects' panel, drawn with the kit's `kitStyles` in
// the page's column (`.moxi-page`). Under the shell's top line, from top to bottom:
//
// - The header: `Projects`; under it one summary line with the count of projects and the
//   counts the page knows (missing folders, rows needing attention, rows folded under
//   `Earlier`); `Add a project` at the right (moved into the empty state when there are no
//   projects).
// - The toolbar (past twelve projects): a find field by name or folder (`/` focuses it via
//   `listKeys`), a `Kind` filter when the list holds more than one kind, and `<n> of <m>
//   projects` while either narrows the list.
// - One boxed table (`role="table"`), with columns Project (plain status mark and key),
//   Folder (in `~` form), Kind, Status (what other modules report), Last active, Act
//   (`Change folder` on a closed row whose folder is missing), and the row element's
//   chevron. The Project cell also holds `<moxi-ui-pin own>` of the kind `project`,
//   at the cell's end, shown while the row is hovered or holds the focus (and beside
//   the name on a device without hover); it pins the
//   project to the front of Home's Projects row, and a press on it doesn't reach the row. Under 960 px of box Kind goes first, then Folder under 800 px (both stay
//   readable in the opened row); at 720 px and under each row is a stacked card with its
//   column labels. Each row is a `<moxi-ui-row layout="table">`: its chevron (or a click
//   on its line) opens it in place, and its `note` draws the problem line under a missing
//   folder or a failed project. The rows are by key until every facts component has
//   reported once, or for 3 s; then, with an activity source, bad news first and the rest
//   by latest activity, with an open row keeping its place.
// - `Earlier` (past twelve projects with an all-activity source): a boxed fold under the
//   main table for projects not used in 30 days, with `Show`/`Hide` revealing the same
//   table columns and the same pin.
// - Folders that are not projects: a second section under the list (`Not a project`, or
//   `Worked in this week` when there is no project), in its own box, each folder an
//   activity source said was worked in, newest first, with `Add` at the right, which opens
//   the Add panel with the folder and the name filled. Five, then how many more, with `Show`.
// - The address: the route opens the list (`""`), a project (`open/<key>`, scrolled to),
//   a project for its edit (`edit/<key>`) or its remove (`remove/<key>`), or the add
//   (`add`); a key is matched ignoring case (`address.ts`). One thing is open at a time,
//   and the page rewrites the browser's address with `history.replaceState` whenever what
//   is open changes, so Back leaves the page. A route is opened once the list is read; a
//   key that is no project opens the list, with one dim line at its foot.
// - The list's states: nothing for 400 ms, then `Reading…`; while projects' page server
//   isn't answering, one `<moxi-ui-notice kind="failure">` over the last list, dim and
//   with no acts; a store that refuses, one `<moxi-ui-notice kind="failure">` with its
//   reason and fix and no rows; no project, `<moxi-ui-empty>` with `No projects yet.`,
//   what a project is and `Add a project`.
// - The facts: every present module that declares a `project-facts` component has it
//   placed, once, into one hidden host, with the `projects` attribute (every project the
//   page holds) and `open` (the opened one's key). Each report replaces that module's
//   last; reports heard within one frame are drawn together. A module that goes takes
//   its component and its report with it. The contract is projects' README, "Facts on the
//   Projects page".
// - The GitHub row: when a project opens, and at each read while it is open, the page
//   reads `/api/github` for it, apart from the list, which never waits on git; once that
//   answers a repo, `GitHub` shows under `Folder`, a link to it on github.com in a new tab.
// - The panel (`panel.ts`): `Add a project`, and the `add` address, open the Add panel at
//   the window's right edge, and the column moves aside where the window has the room.
//   An opened project's `Edit`, its `Change folder` and the `edit/<key>` address open the
//   Edit panel over it, its folder field focused; closing it leaves the project open.
//   With launcher installed, the opened project's foot also links `Start a session`, which
//   opens Home's box on that project and applies no preset. Without launcher, and on the
//   phone, where Home seats no box, the link is absent.
// - The remove step: an opened project's `Remove`, and the `remove/<key>` address, read
//   `/api/remove-check` and draw under the foot either what goes and what stays, with
//   `Remove from Moxi`, or each thing that refuses it now, with the button off. The step
//   is the confirmation: the press sends `/api/remove` with a `job` minted for it, and is
//   answered at once. A removed project's row becomes one line with `Add it back`, which
//   adds it again as the page held it. Refused since the check, the step is drawn again
//   from a fresh check; refused before the remove was tried, its text shows under the
//   button. With no answer, the outcome kept under the `job` is read once, else the page
//   says it may have been removed. While `/api/where` says a change would be refused, its
//   note shows dim above the button.
//
// Every act sends what the same `moxi projects` verb takes, and every control that acts is
// off while one is on its way. After an act that was done or may have been, the page
// sends `CHANGED` on the document, so it and every projects component read again. The
// page reads the list and the kinds when it opens, when its tab is shown again and on
// `CHANGED`.

import { css, html, LitElement, nothing, unsafeCSS } from "lit";
import { live } from "lit/directives/live.js";
import { keyed } from "lit/directives/keyed.js";
import { repeat } from "lit/directives/repeat.js";
import {
  api, components, gateway, installed, kitStyles, listKeys, navigate, place, subscribe, times, WaitClock,
} from "/m/ui/client.js";

import { keyIn, listState, noSuchProject, NOTHING_OPEN, parseRoute, pathToWrite, READING_AFTER_MS } from "./address.ts";
import type { Address, ListState } from "./address.ts";
import { FACTS_COMPONENT, FACTS_EVENT } from "./facts.ts";
import type { Given } from "./facts.ts";
import {
  CHANGED, Feed, parseAdded, parseGithub, parseKinds, parseListing, parseRemoveCheck, parseRemoveStatus, parseWhere,
} from "./feed.ts";
import type { Kinds, Listed, Listing, Refusal } from "./feed.ts";
import { factsModules, FirstOrder, givenOf, HeldReports, presentModules } from "./frame.ts";
import { PIN_KIND } from "./home-projects-model.ts";
import { COLUMNS, headerOf, HOLD_MS, JOIN, listView, noticeOf } from "./list-model.ts";
import type { HeaderSummary, ListView, ProjectRow } from "./list-model.ts";
import {
  addBackBody, emptySentence, folderAsk, folderGroup, GOES, MAY_BE_REMOVED, mintJob, NO_PROJECTS, NOTHING_CHANGED,
  openedRows, pressedOf, refusedRows, refusedTitle, removedIndex, removedLine, removeStep, sessionRoute,
} from "./opened-model.ts";
import type { FolderGroup, FolderRow, OpenedRow, Pressed } from "./opened-model.ts";
import { PANEL_WIDTH_PX } from "./panel.ts";
import type { PanelAsk } from "./panel.ts";
import { MAY_BE_ADDED } from "./panel-model.ts";
import { actedOf, warningLine } from "./views.ts";
import { kindName } from "./words.ts";

const TAG = "moxi-projects-page";
const TITLE = "Projects";
const ACT_LABEL = "Act";
const OPEN_LABEL = "Open";

/** The list's words the page draws itself. */
const ADD_A_PROJECT = "Add a project";
const CHANGE_FOLDER = "Change folder";
const EDIT = "Edit";
const REMOVE = "Remove";
const START_A_SESSION = "Start a session";
const EARLIER = "Earlier";
const FIND_LABEL = "Find a project by its name or folder";
const FIND_PLACEHOLDER = "Find a project";
const KIND = "Kind";
const ALL = "all";
const CLEAR = "Clear";
const SHOW = "Show";
const HIDE = "Hide";
const GOES_LABEL = "Goes";
const STAYS_LABEL = "Stays";
const REMOVE_FROM_MOXI = "Remove from Moxi";
const CANCEL = "Cancel";
const CLOSE = "Close";
const ADD_IT_BACK = "Add it back";
const ADD = "Add";

/** The window's width from which the panel moves the column; under it the panel lies over
 * the page. */
const SIDE_FROM_PX = 1100;

/** Keeps 12-hour times (e.g. `11:30 PM`) together on one line when a narrow cell wraps. */
const TIME_12H = /\b\d{1,2}:\d{2}\s[AP]M\b/g;
function wholeTimes(text: string) {
  const parts: (string | ReturnType<typeof html>)[] = [];
  let last = 0;
  for (const match of text.matchAll(TIME_12H)) {
    const start = match.index!;
    if (start > last) parts.push(text.slice(last, start));
    parts.push(html`<span class="tm-whole">${match[0]}</span>`);
    last = start + match[0].length;
  }
  if (parts.length === 0) return text;
  if (last < text.length) parts.push(text.slice(last));
  return parts;
}

const STYLES = css`
  :host { display: block; min-width: 0; color: var(--moxi-text); font-family: var(--moxi-font-sans); font-size: 14px;
          line-height: 20px; }
  * { box-sizing: border-box; }
  p { margin: 0; overflow-wrap: anywhere; }
  .moxi-page { font-size: 14px; line-height: 20px; }
  /* Beside the panel, where the window has the room, the host leaves the panel's width
     clear at the right edge; under that width the panel lies over the page. */
  @media (min-width: ${unsafeCSS(SIDE_FROM_PX)}px) {
    :host([data-side]) { margin-right: ${unsafeCSS(PANEL_WIDTH_PX)}px; }
  }

  .notice-wrap { margin-bottom: var(--moxi-space-5); }
  p.state, p.foot, p.said { margin: var(--moxi-space-4) 0 0; padding: 0 2px; overflow-wrap: anywhere; }
  p.state.dim, p.foot { color: var(--moxi-text-dim); }
  p.said { margin-bottom: var(--moxi-space-4); }
  .removed-only { margin-bottom: var(--moxi-space-4); }

  /* Toolbar: find box with / hint, kind filter and narrowed count. */
  .find-box { display: inline-flex; align-items: center; gap: 8px; flex: 1 1 260px; max-width: 440px; min-width: 0;
              height: 36px; padding: 0 var(--moxi-space-3); border: 1px solid var(--moxi-border-strong);
              border-radius: var(--moxi-radius); background: var(--moxi-bg-raised); color: var(--moxi-text-dim); }
  .find-box:focus-within { outline: 2px solid var(--moxi-accent); outline-offset: 1px; }
  .find-box moxi-ui-icon { flex: none; color: var(--moxi-text-dim); }
  .find-box input { flex: 1 1 auto; min-width: 0; height: 34px; padding: 0; border: 0; background: none;
                    color: var(--moxi-text); font: inherit; outline: none; }
  .find-box input::placeholder { color: var(--moxi-text-dim); opacity: 1; }
  .find-box input:focus-visible { outline: none; }
  .find-box .key-hint { flex: none; padding: 0 5px; border: 1px solid var(--moxi-border); border-radius: 4px;
                        color: var(--moxi-text-dim); font: 12px/18px var(--moxi-font-mono); }

  .filt { display: inline-flex; flex-wrap: wrap; align-items: center; gap: 8px 14px; margin-left: auto; min-width: 0; }
  .filt label { display: inline-flex; align-items: center; gap: 8px; color: var(--moxi-text-dim); font-size: 13px; }
  .filt .sel { position: relative; display: inline-flex; align-items: center; height: 36px;
               border: 1px solid var(--moxi-border-strong); border-radius: var(--moxi-radius);
               background: var(--moxi-bg-raised); padding: 0 26px 0 10px; }
  .filt select { appearance: none; border: 0; background: none; color: var(--moxi-text-dim); font: inherit;
                 font-size: 14px; cursor: pointer; outline: none; padding: 0; }
  .filt select.set { color: var(--moxi-text); }
  .filt .sel:focus-within { outline: 2px solid var(--moxi-accent); outline-offset: 1px; }
  .filt .sel .v { position: absolute; right: 10px; top: 50%; transform: translateY(-50%);
                  color: var(--moxi-text-dim); pointer-events: none; }
  .filt .n { color: var(--moxi-text-dim); font-size: 13px; font-variant-numeric: tabular-nums; }
  @media (max-width: 720px) {
    .find-box { flex: 1 1 100%; max-width: none; }
    .find-box .key-hint { display: none; }
    .filt { margin-left: 0; width: 100%; justify-content: space-between; }
  }
  .tm-whole { white-space: nowrap; }

  /* The last list kept while projects' page server isn't answering: every word dim. */
  .grps.kept { --moxi-text: var(--moxi-text-dim); color: var(--moxi-text-dim); }
  .grps { display: grid; gap: var(--moxi-space-6); }
  .grps .moxi-section { margin: 0; }
  .grps .moxi-section-head h2 { display: inline-flex; align-items: center; gap: 8px; }
  .grps .moxi-section-head moxi-ui-icon { color: var(--moxi-text-dim); flex: none; }

  /* The Project column gives short names and the pin room side by side in every state.
     Root font units keep headers and rows aligned as the font gets wider.
     Under 960 px of box Kind goes first, then Folder under 800 px. */
  .projects-table {
    --project-column-min: max(180px, 21rch);
    --moxi-row-columns: minmax(var(--project-column-min), 1.05fr)
      minmax(0, 1.2fr) 116px minmax(0, 1.85fr) 162px 114px;
  }
  @media (min-width: 721px) {
    @container (max-width: 959px) {
      .projects-table { --moxi-row-columns: minmax(var(--project-column-min), 1.05fr)
        minmax(0, 1.2fr) minmax(0, 1.85fr) 162px 114px; }
      .projects-table .c-kind { display: none; }
    }
    @container (max-width: 799px) {
      .projects-table { --moxi-row-columns: minmax(var(--project-column-min), 1.2fr)
        minmax(0, 2fr) 162px 114px; }
      .projects-table .c-folder { display: none; }
    }
  }
  .projects-table .p-name, .folders-table .p-name { color: var(--moxi-text); }
  .projects-table .c-folder, .folders-table .c-folder { overflow-wrap: anywhere; }
  .projects-table .c-status { overflow-wrap: anywhere; }
  .projects-table .c-status .st-text { color: var(--moxi-text); }
  .projects-table .c-status .sep { color: var(--moxi-text-dim); }
  .projects-table .c-active { font-variant-numeric: tabular-nums; }
  .projects-table .c-act, .folders-table .c-act { display: flex; justify-content: flex-end; align-items: center; }
  .projects-table [slot="cell"] .moxi-button, .folders-table [slot="cell"] .moxi-button { white-space: nowrap; }
  .projects-table moxi-ui-row[open] { background: var(--moxi-bg); }
  /* A table that ends its frame gives the frame's bottom corners to its last row: an open
     last card's background then stays inside the rounded border, at any width. */
  .moxi-box > .moxi-table:last-child > :last-child {
    border-bottom-left-radius: var(--moxi-radius-lg); border-bottom-right-radius: var(--moxi-radius-lg); }
  /* The project's cell: its mark and name take the column's width, and the pin sits out
     of the flow at the cell's end so the row's height and the name's place stay the same
     when Pin shows on hover or focus. On a device without hover, Pin always shows, so it
     stays in the flow beside the name and never overlaps it. */
  .projects-table .c-project { position: relative; display: flex; align-items: center; }
  .projects-table .c-project .moxi-state { flex: 0 1 auto; min-width: 0; }
  .projects-table .c-project moxi-ui-pin {
    position: absolute; z-index: 1; right: 12px; top: 50%; transform: translateY(-50%);
    border-radius: var(--moxi-radius);
  }
  .projects-table moxi-ui-row:hover, .projects-table moxi-ui-row:focus-within { --moxi-pin-shown: 1; }
  .projects-table moxi-ui-row:hover .c-project moxi-ui-pin { background: var(--moxi-bg-hover); }
  .projects-table moxi-ui-row:focus-within:not(:hover) .c-project moxi-ui-pin { background: var(--moxi-bg-raised); }
  .projects-table moxi-ui-row[open]:focus-within:not(:hover) .c-project moxi-ui-pin { background: var(--moxi-bg); }
  @media (hover: none) {
    .projects-table .c-project { gap: 4px; }
    .projects-table .c-project moxi-ui-pin {
      position: static; transform: none; margin-left: auto; background: none;
    }
  }

  /* Folders that are not projects: Folder, Activity, Last active, Act (no chevron). */
  .folders-table { --moxi-row-columns: minmax(0, 1.8fr) minmax(0, 1.6fr) minmax(0, 1.2fr) 64px; }
  .folders-table .c-active { font-variant-numeric: tabular-nums; }

  /* At 720 px and under the label row isn't drawn, so the first card takes the frame's top
     corners from it: an open card's background then stays inside the rounded border. */
  @media (max-width: 720px) {
    .projects-table .c-act, .folders-table .c-act { justify-content: flex-start; padding-top: 6px; }
    .projects-table [slot="cell"]:empty, .folders-table [slot="cell"]:empty { display: none; }
    .moxi-box > .moxi-table > .moxi-labels:first-child + * {
      border-radius: var(--moxi-radius-lg) var(--moxi-radius-lg) 0 0; }
  }

  /* Earlier fold bar and More folders bar inside their boxes. */
  .earlier-bar, .more-row { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center;
                            gap: 8px 14px; padding: 10px 14px; color: var(--moxi-text-dim); font-size: 13px; }
  .earlier-bar b { color: var(--moxi-text); font-weight: 600; }
  .earlier-table { border-top: 1px solid var(--moxi-border); }
  .more-row { border-top: 1px solid var(--moxi-border); }

  /* A removed project's one line, in its place inside the table: dim, with its act in text colour. */
  .gone { display: block; border-top: 1px solid var(--moxi-border); }
  .gone-cell { padding: 10px 14px; color: var(--moxi-text-dim); overflow-wrap: anywhere; }
  .gone button { margin-left: 14px; padding: 0; border: 0; background: none; font: inherit; color: var(--moxi-text);
                 cursor: pointer; }
  .gone button:hover:not(:disabled) { text-decoration: underline; }
  .gone button:disabled { color: var(--moxi-text-dim); cursor: default; }
  .gone p { margin: 2px 0 0; }
  .gone p.gone-warn { color: var(--moxi-text); }

  /* The opened project: one labelled row each, the label dim at the left in a 96 px
     column that keeps 8 px clear of the row's words (a longer label wraps), the link dim
     at the right. */
  .detail { min-width: 0; margin: 6px 0 2px; padding-top: 8px; border-top: 1px solid var(--moxi-border);
            font-size: 13px; line-height: 18px; cursor: auto; }
  .opened { min-width: 0; }
  .orow { display: grid; grid-template-columns: 96px minmax(0, 1fr) auto; padding: 3px 0; align-items: baseline;
          min-width: 0; }
  .orow .ok { min-width: 0; padding-right: 8px; color: var(--moxi-text-dim); overflow-wrap: anywhere; }
  .orow .ol { min-width: 0; overflow-wrap: anywhere; }
  .orow .ol p { margin: 0; }
  .orow .ol .d { color: var(--moxi-text-dim); }
  .orow .ol strong { font-weight: 600; color: var(--moxi-text); }
  .orow .ol a.out { color: inherit; text-decoration: underline; text-decoration-color: var(--moxi-border); }
  .orow .ol a.out:hover { text-decoration-color: currentColor; }
  .orow .oa { padding-left: 18px; color: var(--moxi-text-dim); text-decoration: none; white-space: nowrap; }
  .orow .oa:hover { text-decoration: underline; }
  .orow button.oa { padding: 0 0 0 18px; margin: 0; border: 0; background: none; font: inherit; cursor: pointer;
                    color: var(--moxi-text); }
  .foot { display: flex; flex-wrap: wrap; gap: 6px 18px; padding: 9px 0 0 96px; }
  .foot button { padding: 0; margin: 0; border: 0; background: none; font: inherit; cursor: pointer;
                 color: var(--moxi-text-dim); }
  .foot button.on { color: var(--moxi-text); }
  .foot a { color: var(--moxi-text-dim); text-decoration: none; }
  .foot a:hover { text-decoration: underline; }

  /* The remove step, under the foot and in line with the rows' words. */
  .step { display: grid; gap: 6px; margin: 10px 0 2px 96px; padding-top: 10px; border-top: 1px solid var(--moxi-border);
          min-width: 0; }
  .step .orow { padding: 0; }
  .step .q { margin: 0; font-size: 14px; line-height: 20px; font-weight: 600; overflow-wrap: anywhere; }
  .step p.dim { margin: 0; color: var(--moxi-text-dim); overflow-wrap: anywhere; }
  .step .then { padding-left: 96px; }
  .step .btns.then { padding-left: 0; }
  .step .btns { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 18px; padding: 4px 0 2px; }
  .step button.btn { padding: 5px 13px; border: 1px solid var(--moxi-border-strong); border-radius: 7px; background: none;
                     color: var(--moxi-text); font: inherit; font-size: 14px; line-height: 20px; cursor: pointer; }
  .step button.btn:hover:not(:disabled) { background: var(--moxi-bg-hover); }
  .step button.btn:disabled { color: var(--moxi-text-dim); border-color: var(--moxi-border); cursor: default; }
  .step button.lnk { padding: 0; border: 0; background: none; color: var(--moxi-text-dim); font: inherit; font-size: 14px;
                     line-height: 20px; cursor: pointer; }
  @media (max-width: 720px) {
    .opened .orow { display: flex; flex-wrap: wrap; column-gap: 18px; }
    .opened .ok { flex: 0 0 100%; box-sizing: border-box; }
    .opened .ol { flex: 1 1 180px; }
    .opened .orow .oa { padding-left: 0; max-width: 100%; white-space: normal; overflow-wrap: anywhere; }
    .foot { padding-left: 0; }
    .step { margin-left: 0; }
    .step .orow { grid-template-columns: minmax(0, 1fr) auto; }
    .step .ok { grid-column: 1 / -1; }
    .step .then { padding-left: 0; }
  }
`;

/** The open project's remove step. */
interface Step {
  key: string;
  /** `/api/remove-check`'s refusals; null until it is read. */
  refusals: Refusal[] | null;
  /** The check couldn't be read: what its answer said. */
  failed: string | null;
  /** `/api/where`'s note: what a change would be refused with now. */
  note: string | null;
  sending: boolean;
  /** Under the button: a refusal's text, or that it may have been removed. */
  said: string | null;
}

/** A project removed from the page, drawn as one line in its place until it is back. */
interface Removed {
  project: Listed;
  /** The key drawn before it when it went. */
  after: string | null;
  sending: boolean;
  said: string | null;
  /** What the remove could not clear of what was kept under the project's key. */
  warnings: string[];
}

export class ProjectsPage extends LitElement {
  static styles = [kitStyles, STYLES];

  static properties = {
    route: { type: String },
  };

  route = "";

  #list: Feed<Listing> | null = null;
  #kinds: Feed<Kinds> | null = null;
  /** The key of the project that is open, as stored. */
  #open: string | null = null;
  /** What the open project was opened for: its address's piece. */
  #openFor: "open" | "edit" | "remove" = "open";
  /** `Add a project` was pressed, or the address said `add`: the add is what is open, in
   * the panel, which opens with this. */
  #adding: PanelAsk | null = null;
  /** The route given, opened once the list is read; null once it is. */
  #pending: Address | null = null;
  /** The key of an address that named no project, said at the list's foot. */
  #unknown: string | null = null;
  /** The opened row takes the view once drawn. */
  #scrollTo: "open" | null = null;
  /** The first read's wait, for its `Reading…`. */
  #waited = new WaitClock(READING_AFTER_MS);
  #step: Step | null = null;
  /** Counts the steps opened, so an answer for one left behind is dropped. */
  #steps = 0;
  #removed: Removed | null = null;
  /** A line at the list's top: what a step said of a project no longer listed. */
  #told: string | null = null;
  /** `/api/github`'s answer for the open project, by its key; null until it is read. */
  #github: { key: string; repo: string | null } | null = null;
  /** Counts the GitHub reads sent, so an answer overtaken by a later one is dropped. */
  #githubReads = 0;

  // The list's choices: the find field, the kind filter, the `Earlier` fold shown, and the
  // keys in the order last drawn, so the open row keeps its place, with whether that draw
  // was by key while the first order was held.
  #typed = "";
  #kind: string | null = null;
  #earlierShown = false;
  /** `Show` was pressed under the folders that are not projects. */
  #foldersShown = false;
  #order: string[] = [];
  #orderWasHeld = true;

  // The facts: the shell's module list as last heard (undefined before it is), the hidden
  // host, the components placed and being placed by module, each component's element name
  // by module, and the `projects` attribute as last given.
  #modules: unknown = undefined;
  #host: HTMLDivElement;
  #facts = new Map<string, Element>();
  #placing = new Set<string>();
  #wanted: string[] = [];
  #modulesOf = new Map<string, string>();
  #given: Given[] = [];
  #givenText = "[]";
  #reports: HeldReports;
  #first = new FirstOrder(Date.now());
  #holdTimer: ReturnType<typeof setTimeout> | null = null;
  #stop: (() => void) | null = null;
  #keys: { stop(): void } | null = null;

  #again = (): void => {
    this.#readAll();
  };
  #shown = (): void => {
    if (document.visibilityState === "visible") this.#readAll();
  };

  constructor() {
    super();
    this.#host = document.createElement("div");
    this.#host.hidden = true;
    this.#host.dataset.part = "facts";
    this.#host.addEventListener(FACTS_EVENT, (event) => {
      event.stopPropagation();
      const module = this.#modulesOf.get((event.target as Element).localName);
      if (module !== undefined && this.#wanted.includes(module)) {
        this.#reports.heard(module, (event as CustomEvent).detail, this.#given, this.#open);
      }
    });
    this.#reports = new HeldReports((draw) => { requestAnimationFrame(() => draw()); }, () => this.requestUpdate(),
                                    (module, refused) => console.warn(`moxi: ${module}'s project facts refused in part:\n${
                                      refused.join("\n")}`));
  }

  connectedCallback(): void {
    super.connectedCallback();
    const changed = (): void => this.requestUpdate();
    this.#first = new FirstOrder(Date.now());
    this.#holdTimer = setTimeout(() => this.requestUpdate(), HOLD_MS);
    this.#waited.start(() => this.requestUpdate());
    this.#pending = parseRoute(this.route);
    this.#list = new Feed<Listing>(() => api("projects", "api/projects"), parseListing, () => this.#listed());
    this.#kinds = new Feed<Kinds>(() => api("projects", "api/kinds"), parseKinds, changed);
    this.#readAll();
    this.#stop = subscribe("ui", "modules", (data) => {
      this.#modules = data;
      this.#seat();
    });
    this.#keys = listKeys({
      find: () => {
        const input = this.renderRoot.querySelector<HTMLInputElement>('[data-part="find"] input');
        if (input === null) return;
        input.focus();
        input.select();
      },
    });
    document.addEventListener("visibilitychange", this.#shown);
    document.addEventListener(CHANGED, this.#again);
  }

  disconnectedCallback(): void {
    super.disconnectedCallback();
    for (const feed of [this.#list, this.#kinds]) feed?.close();
    this.#list = this.#kinds = null;
    this.#stop?.();
    this.#stop = null;
    this.#keys?.stop();
    this.#keys = null;
    if (this.#holdTimer !== null) clearTimeout(this.#holdTimer);
    this.#holdTimer = null;
    this.#waited.stop();
    this.#wanted = [];
    for (const [module, element] of this.#facts) {
      element.remove();
      this.#reports.forget(module);
    }
    this.#facts.clear();
    this.#modules = undefined;
    document.removeEventListener("visibilitychange", this.#shown);
    document.removeEventListener(CHANGED, this.#again);
  }

  #readAll(): void {
    void this.#list?.refresh();
    void this.#kinds?.refresh();
    if (this.#open !== null) void this.#readGithub(this.#open);
  }

  /** Reads the GitHub repo `key`'s root names, apart from the list, which never waits on
   * it; the answer is drawn while `key` is still the open project. */
  async #readGithub(key: string): Promise<void> {
    const mine = ++this.#githubReads;
    let answer;
    try {
      answer = await api("projects", `api/github?key=${encodeURIComponent(key)}`);
    } catch {
      return;
    }
    if (mine !== this.#githubReads || this.#open !== key) return;
    const value = answer.status === 200 ? parseGithub(answer.data) : null;
    this.#github = { key, repo: value?.github ?? null };
    this.requestUpdate();
  }

  protected willUpdate(changed: Map<PropertyKey, unknown>): void {
    if (changed.has("route") && this.isConnected) {
      this.#pending = parseRoute(this.route);
      this.#openPending();
    }
  }

  /** The list was read: the facts components are given what changed, an open project
   * that is no longer listed closes, and a route given before the list was read is
   * opened. */
  #listed(): void {
    const projects = this.#list?.value?.projects ?? [];
    if (this.#list?.value != null) {
      const given = givenOf(projects);
      const text = JSON.stringify(given);
      if (text !== this.#givenText) {
        this.#given = given;
        this.#givenText = text;
        for (const element of this.#facts.values()) element.setAttribute("projects", text);
      }
    }
    if (this.#open !== null && this.#list?.failure === null) {
      const open = projects.find((p) => p.key === this.#open) ?? null;
      if (open === null) {
        // What its step said is said at the list's top.
        if (this.#step?.said != null) this.#told = this.#step.said;
        this.#close();
        this.#write();
      }
    }
    const removed = this.#removed;
    if (removed !== null && keyIn(projects, removed.project.key) !== null) this.#removed = null;
    this.#openPending();
    this.#seat();
    this.requestUpdate();
  }

  // -- the address ---------------------------------------------------------------------------

  /** What is open, as an address. */
  #address(): Address {
    if (this.#open !== null) return { piece: this.#openFor, key: this.#open };
    return this.#adding !== null ? { piece: "add" } : NOTHING_OPEN;
  }

  /** Puts what is open in the browser's address, rewriting the entry the page is on. */
  #write(): void {
    const path = pathToWrite(this.#address(), location.pathname);
    if (path !== null) history.replaceState(history.state, "", path);
  }

  /** Opens the route given, once the list has been read. */
  #openPending(): void {
    const address = this.#pending;
    const list = this.#list;
    if (address === null || list?.value == null || list.failure !== null) return;
    this.#pending = null;
    this.#unknown = null;
    if (address.piece === "list") {
      this.#close();
    } else if (address.piece === "add") {
      this.#close();
      this.#adding = { mode: "add" };
    } else {
      const key = keyIn(list.value.projects, address.key);
      const project = key === null ? null : this.#find(key);
      if (project === null) {
        this.#close();
        this.#unknown = address.key;
      } else {
        this.#openProject(project, address.piece);
        this.#scrollTo = "open";
      }
    }
    this.#write();
    this.requestUpdate();
  }

  /** Nothing is open. */
  #close(): void {
    this.#setOpen(null);
    this.#openFor = "open";
    this.#adding = null;
    this.#step = null;
  }

  /** `project` is open, for `piece`; for its remove, the step is read anew. */
  #openProject(project: Listed, piece: "open" | "edit" | "remove"): void {
    this.#setOpen(project.key);
    if (piece !== "remove") this.#step = null;
    else if (this.#openFor !== "remove" || this.#step?.key !== project.key) this.#openStep(project.key);
    this.#openFor = piece;
    this.#adding = null;
  }

  #find(key: string | null): Listed | null {
    if (key === null) return null;
    return this.#list?.value?.projects.find((project) => project.key === key) ?? null;
  }

  // -- the facts components --------------------------------------------------------------

  /** Places the facts component of each module now present that declares one and is not
   * placed, and takes away those of modules gone. Nothing is placed before the list is
   * first read, so every component starts with the projects. */
  #seat(): void {
    if (this.#modules === undefined || this.#list?.value == null) return;
    const wanted = factsModules(this.#modules, (module) => this.#facts.has(module)
      || components(module).some((item) => item.name === FACTS_COMPONENT));
    this.#wanted = wanted;
    for (const module of wanted) {
      const element = components(module).find((item) => item.name === FACTS_COMPONENT)?.element;
      if (element !== undefined) this.#modulesOf.set(element, module);
    }
    for (const [module, element] of [...this.#facts]) {
      if (wanted.includes(module)) continue;
      element.remove();
      this.#facts.delete(module);
      this.#reports.forget(module);
    }
    for (const module of wanted) {
      if (!this.#facts.has(module) && !this.#placing.has(module)) void this.#placeFacts(module);
    }
    this.requestUpdate();
  }

  async #placeFacts(module: string): Promise<void> {
    this.#placing.add(module);
    let element: Element | null = null;
    try {
      element = await place(this.#host, module, FACTS_COMPONENT, this.#factsAttributes());
    } catch (exc) {
      console.error(`moxi: ${module}'s project facts could not be placed`, exc);
    }
    this.#placing.delete(module);
    if (element !== null && this.isConnected && this.#wanted.includes(module) && !this.#facts.has(module)) {
      // What changed while its script loaded.
      element.setAttribute("projects", this.#givenText);
      if (this.#open === null) element.removeAttribute("open");
      else element.setAttribute("open", this.#open);
      this.#facts.set(module, element);
    } else {
      element?.remove();
    }
    this.requestUpdate();
  }

  #factsAttributes(): Record<string, string> {
    return this.#open === null ? { projects: this.#givenText } : { projects: this.#givenText, open: this.#open };
  }

  /** Opens `key`'s project, or closes it with null, and tells every facts component. */
  #setOpen(key: string | null): void {
    if (key === this.#open) return;
    this.#open = key;
    this.#github = null;
    if (key !== null) void this.#readGithub(key);
    for (const element of this.#facts.values()) {
      if (key === null) element.removeAttribute("open");
      else element.setAttribute("open", key);
    }
  }

  // -- acts --------------------------------------------------------------------------------

  /** Something projects keeps may have changed: tell every projects component, this page
   * among them, to read again. */
  #changed(): void {
    document.dispatchEvent(new Event(CHANGED));
  }

  // -- the remove step ----------------------------------------------------------------------

  /** Opens the step for `key`: what a remove would meet now, and where a change would be
   * refused, are read. */
  #openStep(key: string): void {
    this.#steps += 1;
    this.#step = { key, refusals: null, failed: null, note: null, sending: false, said: null };
    void this.#readCheck(this.#steps);
    void this.#readWhere(this.#steps);
  }

  /** The step `mine`, while it is still the one open. */
  #stepOf(mine: number): Step | null {
    return mine === this.#steps ? this.#step : null;
  }

  async #readCheck(mine: number): Promise<void> {
    const key = this.#stepOf(mine)?.key;
    if (key === undefined) return;
    let answer;
    try {
      answer = await api("projects", `api/remove-check?key=${encodeURIComponent(key)}`);
    } catch {
      answer = { status: 0, data: null };
    }
    const step = this.#stepOf(mine);
    if (step === null) return;
    const check = actedOf(answer.status, answer.data, parseRemoveCheck);
    this.#step = check.outcome === "done" ? { ...step, refusals: check.value.refusals, failed: null }
      : { ...step, failed: check.text };
    this.requestUpdate();
  }

  async #readWhere(mine: number): Promise<void> {
    let answer;
    try {
      answer = await api("projects", "api/where");
    } catch {
      return;
    }
    const step = this.#stepOf(mine);
    if (step === null) return;
    this.#step = { ...step, note: answer.status === 200 ? parseWhere(answer.data)?.note ?? null : null };
    this.requestUpdate();
  }

  /** `Remove from Moxi`: the remove is sent under a `job` of its own, and its answer drawn. */
  async #press(project: Listed): Promise<void> {
    const mine = this.#steps;
    const step = this.#stepOf(mine);
    if (step === null || step.sending || step.refusals === null || step.refusals.length > 0) return;
    this.#step = { ...step, sending: true, said: null };
    this.requestUpdate();
    const job = mintJob();
    const pressed = await this.#sendRemove(project.key, job);
    if (pressed.outcome === "removed") {
      const index = this.#order.indexOf(project.key);
      this.#removed = { project, after: index > 0 ? this.#order[index - 1] : null, sending: false, said: null,
                        warnings: pressed.warnings };
      if (this.#open === project.key) {
        this.#close();
        this.#write();
      }
      this.#changed();
    } else if (pressed.outcome === "held") {
      // Something changed since the check: the step is drawn from a fresh one.
      await this.#readCheck(mine);
      const now = this.#stepOf(mine);
      if (now !== null) {
        const held = now.refusals !== null && now.refusals.length > 0;
        this.#step = { ...now, sending: false, said: held ? null : pressed.reason };
      }
    } else {
      const now = this.#stepOf(mine);
      if (now !== null) {
        this.#step = { ...now, sending: false, said: pressed.outcome === "refused" ? pressed.text : MAY_BE_REMOVED };
      }
      if (pressed.outcome === "unknown") this.#changed();
    }
    this.requestUpdate();
  }

  /** Sends the remove of `key` under `job`; with no answer, reads the outcome kept under
   * `job` once. */
  async #sendRemove(key: string, job: string): Promise<Pressed> {
    let answer;
    try {
      answer = await api("projects", "api/remove", { key, job });
    } catch {
      answer = { status: 0, data: null };
    }
    const acted = actedOf(answer.status, answer.data, parseRemoveStatus);
    if (acted.outcome === "done") return pressedOf(acted.value);
    if (acted.outcome === "refused") return { outcome: "refused", text: acted.text };
    try {
      const kept = await api("projects", `api/remove-status?job=${job}`);
      const status = kept.status === 200 ? parseRemoveStatus(kept.data) : null;
      if (status !== null) return pressedOf(status);
    } catch {
      // Nothing more can be read: it may have been removed.
    }
    return { outcome: "unknown" };
  }

  /** `Add it back`: the removed project is added again as the page held it. */
  async #addBack(): Promise<void> {
    const removed = this.#removed;
    if (removed === null || removed.sending) return;
    this.#removed = { ...removed, sending: true, said: null };
    this.requestUpdate();
    let answer;
    try {
      answer = await api("projects", "api/add",
                         addBackBody(removed.project, { notesInstalled: this.#list?.value?.notes_installed ?? false }));
    } catch {
      answer = { status: 0, data: null };
    }
    const acted = actedOf(answer.status, answer.data, parseAdded);
    if (this.#removed?.project.key === removed.project.key) {
      this.#removed = acted.outcome === "done" ? null
        : { ...this.#removed, sending: false, said: acted.outcome === "refused" ? acted.text : MAY_BE_ADDED };
    }
    if (acted.outcome !== "refused") this.#changed();
    this.requestUpdate();
  }

  // -- rendering ---------------------------------------------------------------------------

  render() {
    const list = this.#list;
    if (list === null) return nothing;
    const state = listState(list, this.#waited.waitedMs());
    const notice = noticeOf(state);
    if (state.state === "gone") {
      return html`<section class="moxi-page" data-part="list" data-state="gone">
        ${this.#header(null, false)}
        ${notice !== null ? html`<div class="notice-wrap"><moxi-ui-notice kind="failure" summary=${notice.summary}
          data-line="failed"></moxi-ui-notice></div>` : nothing}
      </section>`;
    }
    const ask = this.#panelAsk();
    // A panel of its own for each thing it opens for: what it holds is that thing's alone.
    return html`${this.#listPart(list, state)}
      ${ask !== null ? keyed(JSON.stringify(ask), html`<moxi-projects-panel .ask=${ask} .listing=${list.value}
        .kinds=${this.#kinds?.value ?? null} ?hidden=${!state.acts}
        @moxi-projects-panel-close=${() => this.#closePanel()}></moxi-projects-panel>`) : nothing}
      ${this.#host}`;
  }

  /** What the panel is open for: the add, or the open project's edit; null while it is
   * closed. */
  #panelAsk(): PanelAsk | null {
    if (this.#adding !== null) return this.#adding;
    return this.#open !== null && this.#openFor === "edit" ? { mode: "edit", key: this.#open } : null;
  }

  #listPart(list: Feed<Listing>, state: ListState) {
    const told = this.#told;
    const notice = noticeOf(state);
    const listing = state.rows ? list.value : null;
    const reports = this.#reports.reports();
    // Which components it places is known only once the shell's module list is heard and
    // the list is read (nothing is placed before); until then the first order holds.
    const placed = this.#modules === undefined || list.value == null ? null
      : this.#facts.size + this.#placing.size;
    const held = this.#first.held(placed, this.#reports.reported, Date.now());
    // The open row keeps the place it was drawn at, but not a place by key from before the
    // first order: a row opened by its address takes its place in that order when it applies.
    const previous = this.#orderWasHeld ? [] : this.#order;
    this.#orderWasHeld = held;
    const open = state.acts ? this.#open : null;
    const now = Date.now() / 1000;
    const facts = listing === null ? null : { home: listing.home, reports, open, now, times };
    const view = listing !== null && listing.projects.length > 0
      ? listView(listing.projects, facts!, { find: this.#typed, kind: this.#kind, held, previous })
      : null;
    const summary = listing !== null && view !== null ? headerOf(listing.projects, view, facts!) : null;
    const folders = listing === null ? null : folderGroup(reports, {
      home: listing.home, now, hasProjects: listing.projects.length > 0, showAll: this.#foldersShown,
      roots: listing.projects.map((project) => project.root), times });
    const hasProjects = listing !== null && listing.projects.length > 0;
    return html`<section class="moxi-page" data-part="list" data-state=${state.state}>
      ${this.#header(summary, state.acts && hasProjects)}
      ${state.state === "loading" && state.line !== null
        ? html`<p class="state dim" data-line="reading" role="status">${state.line}</p>` : nothing}
      ${notice !== null ? html`<div class="notice-wrap"><moxi-ui-notice kind="failure" summary=${notice.summary}
        cause=${notice.cause ?? nothing} data-line="failed"></moxi-ui-notice></div>` : nothing}
      ${told !== null && state.acts ? html`<p class="said" data-line="said" role="status">${told}</p>` : nothing}
      ${listing === null ? nothing : !hasProjects ? state.acts ? html`${
          this.#removed !== null ? html`<div class="moxi-box removed-only">${this.#removedPart(this.#removed)}</div>`
            : nothing}
          <moxi-ui-empty icon="project" line=${NO_PROJECTS} detail=${emptySentence(reports)} data-part="empty">
            <button type="button" slot="act" class="moxi-button" data-action="add" @click=${() => this.#add()}>
              <moxi-ui-icon name="add"></moxi-ui-icon>${ADD_A_PROJECT}
            </button>
          </moxi-ui-empty>
          ${folders !== null ? html`<div class="grps">${this.#foldersPart(folders, true)}</div>` : nothing}` : nothing
        : this.#rows(listing, view!, folders, state.acts)}
      ${this.#unknown !== null && state.acts ? html`<p class="foot" data-line="unknown">${noSuchProject(this.#unknown)}</p>`
        : nothing}
    </section>`;
  }

  /** The page header: `Projects`, its summary counts once projects are listed, and
   * `Add a project` at the right. */
  #header(summary: HeaderSummary | null, add: boolean) {
    return html`<header class="moxi-header">
      <div>
        <h1 class="moxi-title">${TITLE}</h1>
        ${summary !== null ? html`<p class="moxi-summary" data-line="summary"><span data-line="count"><b>${
          summary.countN}</b> ${summary.countWord}</span>${summary.missing > 0
          ? html` · <span data-line="missing"><b>${summary.missing}</b> ${
            summary.missing === 1 ? "missing folder" : "missing folders"}</span>` : nothing}${summary.attention > 0
          ? html` · <span data-line="attention"><b>${summary.attention}</b> ${
            summary.attention === 1 ? "needs attention" : "need attention"}</span>` : nothing}${summary.earlier > 0
          ? html` · <span data-line="earlier-count"><b>${summary.earlier}</b> earlier</span>` : nothing}</p>`
          : nothing}
      </div>
      ${add ? html`<div class="moxi-header-acts"><button type="button" class="moxi-button" data-action="add"
        @click=${() => this.#add()}><moxi-ui-icon name="add"></moxi-ui-icon>${ADD_A_PROJECT}</button></div>`
        : nothing}
    </header>`;
  }

  /** The toolbar (when long), the boxed Projects table, `Earlier` fold, and folders that
   * are not projects; without `acts`, the last list kept dim. */
  #rows(listing: Listing, view: ListView, folders: FolderGroup | null, acts: boolean) {
    this.#order = view.order;
    const byKey = new Map(listing.projects.map((project) => [project.key, project]));
    const row = (item: ProjectRow) => this.#row(byKey.get(item.key) as Listed, item, acts);
    // A project removed here keeps a line where its row was.
    const removed = acts ? this.#removed : null;
    const shown: (ProjectRow | Removed)[] = [...view.rows];
    if (removed !== null) shown.splice(removedIndex(view.rows.map((item) => item.key), removed.after), 0, removed);
    const drawn = (item: ProjectRow | Removed) => ("project" in item ? this.#removedPart(item) : row(item));
    const noMatch = shown.length === 0 && view.shownOf !== null;
    return html`${view.long ? this.#findPart(view) : nothing}
      <div class=${acts ? "grps" : "grps kept"}>
        <section class="moxi-section" data-part="projects">
          ${noMatch ? html`<moxi-ui-empty icon="find" line="No matching projects"
            detail="Try another search or choose all kinds." data-line="no-match"></moxi-ui-empty>`
            : shown.length === 0 ? nothing : html`<div class="moxi-box"><div class="moxi-table projects-table"
              role="table" aria-label=${TITLE}>
              ${this.#projectLabels()}
              ${repeat(shown, (item) => ("project" in item ? `\n${item.project.key}` : item.key), drawn)}
            </div></div>`}
        </section>
        ${view.earlierLine !== null ? html`<section class="moxi-section" data-part="earlier">
          <div class="moxi-box">
            <div class="earlier-bar">
              <span><b>${EARLIER}</b><span class="sep"> · </span><span data-line="earlier">${view.earlierLine}</span></span>
              <button type="button" class="moxi-button moxi-small moxi-quiet" data-action="earlier"
                aria-expanded=${this.#earlierShown ? "true" : "false"}
                @click=${() => { this.#earlierShown = !this.#earlierShown; this.requestUpdate(); }}>${
                this.#earlierShown ? HIDE : SHOW}</button>
            </div>
            ${this.#earlierShown ? html`<div class="moxi-table projects-table earlier-table" role="table"
              aria-label="Earlier projects">
              ${this.#projectLabels()}
              ${repeat(view.earlier, (item) => item.key, row)}
            </div>` : nothing}
          </div>
        </section>` : nothing}
        ${folders !== null ? this.#foldersPart(folders, acts) : nothing}
      </div>`;
  }

  /** Column header row for a projects table. */
  #projectLabels() {
    return html`<div class="moxi-labels" role="row">${COLUMNS.map((column) => html`<div role="columnheader"
      class="c-${column.key}${column.numeric ? " moxi-num" : ""}">${column.label !== "" ? column.label
      : html`<span class="moxi-visually-hidden">${ACT_LABEL}</span>`}</div>`)}<div role="columnheader"><span
      class="moxi-visually-hidden">${OPEN_LABEL}</span></div></div>`;
  }

  /** The folders worked in that are not projects: a boxed table with `Add` at the right,
   * and how many more there are, with `Show` while some are held back. */
  #foldersPart(group: FolderGroup, acts: boolean) {
    return html`<section class="moxi-section" data-part="folders">
      <div class="moxi-section-head">
        <h2><moxi-ui-icon name="project"></moxi-ui-icon><span data-line="folders">${group.label}</span><span
          class="moxi-chip moxi-count">${group.rows.length}</span></h2>
      </div>
      <div class="moxi-box">
        <div class="moxi-table folders-table" role="table" aria-label=${group.label}>
          <div class="moxi-labels" role="row">
            <div role="columnheader" class="c-folder">Folder</div>
            <div role="columnheader" class="c-status">Activity</div>
            <div role="columnheader" class="c-active moxi-num">Last active</div>
            <div role="columnheader" class="c-act"><span class="moxi-visually-hidden">${ACT_LABEL}</span></div>
          </div>
          ${repeat(group.rows, (item) => item.folder, (item) => this.#folderRow(item, acts))}
        </div>
        ${group.more !== null ? html`<div class="more-row"><span data-line="more-folders">${group.more}</span>${
          group.canShow && acts ? html`<button type="button" class="moxi-button moxi-small moxi-quiet"
            data-action="show-folders" @click=${() => { this.#foldersShown = true; this.requestUpdate(); }}>${
            SHOW}</button>` : nothing}</div>` : nothing}
      </div>
    </section>`;
  }

  #folderRow(item: FolderRow, acts: boolean) {
    return html`<moxi-ui-row layout="table" name=${item.name} data-folder=${item.folder}>
      <div slot="cell" role="cell" class="c-folder"><span class="p-name" data-line="name">${item.name}</span></div>
      <div slot="cell" role="cell" class="c-status" data-label=${item.where !== null ? "Activity" : nothing}>${
        item.where !== null ? html`<span data-line="activity">${item.where}</span>` : nothing}</div>
      <div slot="cell" role="cell" class="c-active moxi-num" data-label="Last active"><span data-line="active">${
        wholeTimes(item.fact)}</span></div>
      <div slot="cell" role="cell" class="c-act">${acts ? html`<button type="button" class="moxi-button moxi-small"
        data-action="add-folder" @click=${(event: Event) => { event.stopPropagation(); this.#addFolder(item); }}>${
        ADD}</button>` : nothing}</div>
    </moxi-ui-row>`;
  }

  #findPart(view: ListView) {
    return html`<div class="moxi-toolbar" data-part="toolbar">
      <div class="find-box" data-part="find">
        <moxi-ui-icon name="find"></moxi-ui-icon>
        <input type="text" aria-label=${FIND_LABEL} placeholder=${FIND_PLACEHOLDER} autocomplete="off"
          spellcheck="false" .value=${live(this.#typed)} @input=${(event: Event) => {
            this.#typed = (event.target as HTMLInputElement).value;
            this.requestUpdate();
          }}>
        ${this.#typed !== "" ? html`<button type="button" class="moxi-button moxi-small moxi-quiet"
          data-action="clear-find" @click=${() => { this.#typed = ""; this.requestUpdate(); }}>${CLEAR}</button>`
          : html`<kbd class="key-hint" aria-hidden="true">/</kbd>`}
      </div>
      ${view.kinds.length > 0 || view.shownOf !== null ? html`<div class="filt" data-part="filters">
        ${view.kinds.length > 0 ? html`<label><span class="k">${KIND}</span><span class="sel"><select
          class=${this.#kind !== null ? "set" : ""} data-action="kind" .value=${live(this.#kind ?? "")}
          @change=${(event: Event) => {
            const value = (event.target as HTMLSelectElement).value;
            this.#kind = value === "" ? null : value;
            this.requestUpdate();
          }}><option value="">${ALL}</option>${view.kinds.map((kind) => html`<option value=${kind}
            ?selected=${kind === this.#kind}>${kindName(kind)}</option>`)}</select><span class="v"
            aria-hidden="true">▾</span></span></label>` : nothing}
        ${view.shownOf !== null ? html`<span class="n" data-line="shown">${view.shownOf}</span>` : nothing}
      </div>` : nothing}
    </div>`;
  }

  #row(project: Listed, row: ProjectRow, acts: boolean) {
    const open = acts && row.act === "Close";
    const statusParts: ReturnType<typeof html>[] = [];
    if (row.statusLead !== null) statusParts.push(html`<span class="moxi-need">${wholeTimes(row.statusLead)}</span>`);
    if (row.statusRest !== null) statusParts.push(html`<span class="st-text">${wholeTimes(row.statusRest)}</span>`);
    if (row.statusTail !== null) statusParts.push(html`<span>${wholeTimes(row.statusTail)}</span>`);
    const hasStatus = statusParts.length > 0;
    return html`<moxi-ui-row layout="table" name=${row.name} note=${row.note ?? nothing} ?toggles=${acts}
        ?open=${open} data-key=${row.key} data-mark=${row.mark}
        @moxi-row-toggle=${() => { if (acts) this.#toggle(project); }}>
      <div slot="cell" role="cell" class="c-project"><span class="moxi-state"><moxi-ui-mark plain
        state=${row.mark}></moxi-ui-mark><span class=${row.need ? "moxi-need" : "p-name"}
        data-line="name">${row.name}</span></span><moxi-ui-pin own kind=${PIN_KIND} key=${row.key}
        label=${row.key}></moxi-ui-pin></div>
      <div slot="cell" role="cell" class="c-folder" data-label="Folder"><span data-line="folder">${row.root}</span></div>
      <div slot="cell" role="cell" class="c-kind" data-label="Kind"><span data-line="kind">${row.kind}</span></div>
      <div slot="cell" role="cell" class="c-status" data-label=${hasStatus ? "Status" : nothing}>${hasStatus
        ? html`<span data-line="status">${statusParts.map((part, i) => i === 0 ? part : html`<span
          class="sep">${JOIN}</span>${part}`)}</span>` : nothing}</div>
      <div slot="cell" role="cell" class="c-active moxi-num" data-label=${row.fact !== null ? "Last active" : nothing}>${
        row.fact !== null ? html`<span data-line="active">${wholeTimes(row.fact)}</span>` : nothing}</div>
      <div slot="cell" role="cell" class="c-act">${acts && row.changeFolder && !open ? html`<button type="button"
        class="moxi-button moxi-small" data-action="change-folder"
        @click=${(event: Event) => { event.stopPropagation(); this.#editOpen(project); }}>${CHANGE_FOLDER}</button>`
        : nothing}</div>
      ${open ? this.#detail(project) : nothing}
    </moxi-ui-row>`;
  }

  /** A removed project's one line, with `Add it back`, and what that came to. */
  #removedPart(removed: Removed) {
    return html`<div class="gone" role="row" data-part="removed" data-key=${removed.project.key}>
      <div role="cell" class="gone-cell">
        <span data-line="removed">${removedLine(removed.project.key)}</span><button type="button" data-action="add-back"
          ?disabled=${removed.sending} @click=${() => void this.#addBack()}>${ADD_IT_BACK}</button>
        ${removed.said !== null ? html`<p data-line="said" role="status">${removed.said}</p>` : nothing}
        ${removed.warnings.map((line) => html`<p class="gone-warn" data-line="remove-warning" role="status">${
          warningLine(line)}</p>`)}
      </div>
    </div>`;
  }

  /** The row's chevron or line: the row opens, or closes, and the address says so. */
  #toggle(project: Listed): void {
    if (this.#open === project.key) this.#close();
    else this.#openProject(project, "open");
    this.#unknown = null;
    this.#told = null;
    this.#write();
    this.requestUpdate();
  }

  /** `Edit` in the opened project's foot, or `Change folder`: the project opens with the
   * Edit panel over it, its folder field focused. */
  #editOpen(project: Listed): void {
    this.#openProject(project, "edit");
    this.#unknown = null;
    this.#write();
    this.requestUpdate();
    // A panel already open for it keeps its values, and takes the focus again.
    void this.updateComplete.then(() => this.renderRoot.querySelector<HTMLElement>("moxi-projects-panel")?.focus());
  }

  /** `Remove` in the opened project's foot: it is open for its remove. */
  #removeOpen(project: Listed): void {
    this.#openProject(project, "remove");
    this.#unknown = null;
    this.#told = null;
    this.#write();
    this.requestUpdate();
  }

  /** `Add a project`: the add is what is open, in the panel. */
  #add(): void {
    this.#close();
    this.#unknown = null;
    this.#told = null;
    this.#adding = { mode: "add" };
    this.#write();
    this.requestUpdate();
  }

  /** A folder row's `Add`: the add is open, with that folder and its name filled. The
   * address says `add`: what is filled lives only in the panel. */
  #addFolder(row: FolderRow): void {
    this.#close();
    this.#unknown = null;
    this.#told = null;
    this.#adding = folderAsk(row);
    this.#write();
    this.requestUpdate();
  }

  /** The panel's `Close`, `Cancel` or Escape, or a save that saved everything. The add
   * closes to nothing open, the focus back on `Add a project`; the edit to its project
   * open, the focus on its `Edit`. */
  #closePanel(): void {
    let focus = '[data-action="add"]';
    if (this.#adding !== null) {
      this.#adding = null;
    } else if (this.#open !== null && this.#openFor === "edit") {
      this.#openFor = "open";
      focus = `moxi-ui-row[data-key="${CSS.escape(this.#open)}"] [data-part="foot"] [data-action="edit"]`;
    }
    this.#write();
    this.requestUpdate();
    void this.updateComplete.then(() => this.renderRoot.querySelector<HTMLElement>(focus)?.focus());
  }

  /** The opened project: its labelled rows, then the foot, `Edit` and `Remove`, and, with
   * launcher installed and at the desk, `Start a session`, and under it the remove step
   * while it is open for its remove. */
  #detail(project: Listed) {
    const listing = this.#list?.value;
    const rows = openedRows(project, { home: listing?.home ?? null, notesInstalled: listing?.notes_installed ?? false,
                                       reports: this.#reports.reports(), installed: presentModules(this.#modules),
                                       github: this.#github?.key === project.key ? this.#github.repo : null });
    return html`<div class="detail">
      <div class="opened" data-part="opened">${rows.map((item) => this.#openedRow(project, item))}</div>
      <div class="foot" data-part="foot">
        <button type="button" data-action="edit" class=${this.#openFor === "remove" ? "" : "on"}
          aria-pressed=${this.#openFor === "edit" ? "true" : "false"}
          @click=${() => this.#editOpen(project)}>${EDIT}</button>
        <button type="button" data-action="remove" class=${this.#openFor === "remove" ? "on" : ""}
          aria-pressed=${this.#openFor === "remove" ? "true" : "false"}
          @click=${() => this.#removeOpen(project)}>${REMOVE}</button>
        ${installed("launcher") && !gateway() ? this.#startSession(project) : nothing}
      </div>
      ${this.#openFor === "remove" && this.#step?.key === project.key ? this.#stepPart(project, this.#step) : nothing}
    </div>`;
  }

  /** `Start a session` on an opened project: Home's box on that project, with no preset. */
  #startSession(project: Listed) {
    const route = sessionRoute(project.key);
    return html`<a href=${`/m/ui/${route}`} data-action="start" @click=${(event: MouseEvent) => {
      if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      navigate("ui", route);
    }}>${START_A_SESSION}</a>`;
  }

  /** The remove step: nothing until the check is read; then what goes and what stays,
   * with `Remove from Moxi` and `Cancel`, or what refuses it now, with the button off and
   * `Close`. */
  #stepPart(project: Listed, step: Step) {
    if (step.refusals === null) {
      return step.failed === null ? nothing : html`<div class="step" data-part="remove" data-state="failed">
        <p class="dim" data-line="said" role="status">${step.failed}</p>
        <div class="btns"><button type="button" class="lnk" data-action="cancel"
          @click=${() => this.#leaveStep(project)}>${CLOSE}</button></div></div>`;
    }
    const listing = this.#list?.value;
    const facts = { home: listing?.home ?? null, notesInstalled: listing?.notes_installed ?? false,
                    reports: this.#reports.reports(), installed: presentModules(this.#modules) };
    const refused = step.refusals.length > 0;
    const busy = step.sending;
    const tail = html`
      ${step.note !== null ? html`<p class="dim then" data-line="note">${step.note}</p>` : nothing}
      <div class="btns then">
        <button type="button" class="btn" data-action="remove-press" ?disabled=${refused || busy}
          @click=${() => void this.#press(project)}>${REMOVE_FROM_MOXI}</button>
        <button type="button" class="lnk" data-action="cancel" @click=${() => this.#leaveStep(project)}>${
          refused ? CLOSE : CANCEL}</button>
      </div>
      ${step.said !== null ? html`<p class="dim then" data-line="said" role="status">${step.said}</p>` : nothing}`;
    if (refused) {
      const rows = refusedRows(project, step.refusals, (module) => this.#pageTitle(module));
      return html`<div class="step" data-part="remove" data-state="refused">
        <p class="q" data-line="title">${refusedTitle(project.key)}</p>
        ${rows.map((item) => html`<div class="orow" data-label=${item.label}><span class="ok">${item.label}</span>
          <div class="ol">${item.lines.map((line) => html`<p>${line}</p>`)}</div>
          ${item.page !== null ? this.#pageLink(item.page, item.label)
            : item.edit ? html`<button type="button" class="oa" data-action="edit"
              @click=${() => this.#editOpen(project)}>${EDIT}</button>` : nothing}</div>`)}
        <p class="dim then" data-line="unchanged">${NOTHING_CHANGED}</p>
        ${tail}</div>`;
    }
    const words = removeStep(project, facts);
    return html`<div class="step" data-part="remove" data-state="ask">
      <p class="q" data-line="title">${words.title}</p>
      <div class="orow" data-label=${GOES_LABEL}><span class="ok">${GOES_LABEL}</span><div class="ol"><p>${GOES}</p></div></div>
      ${words.stays.length > 0 ? html`<div class="orow" data-label=${STAYS_LABEL}><span class="ok">${STAYS_LABEL}</span>
        <div class="ol">${words.stays.map((line) => html`<p>${line}</p>`)}</div></div>` : nothing}
      <p class="dim then" data-line="foot">${words.foot}</p>
      ${tail}</div>`;
  }

  /** A module's page title, or null when it has no page. */
  #pageTitle(module: string): string | null {
    if (!installed(module)) return null;
    return components(module).find((item) => item.name === "page")?.title ?? null;
  }

  /** A link to `module`'s page, at a row's right. */
  #pageLink(module: string, text: string, route = "") {
    return html`<a class="oa" href=${`/m/${module}/${route}`} data-action="link" @click=${(event: MouseEvent) => {
        if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        navigate(module, route);
      }}>${text}</a>`;
  }

  /** The step's `Cancel` or `Close`: the project stays open, its step gone. */
  #leaveStep(project: Listed): void {
    this.#openProject(project, "open");
    this.#write();
    this.requestUpdate();
    void this.updateComplete.then(() => this.renderRoot.querySelector<HTMLElement>(
      `moxi-ui-row[data-key="${CSS.escape(project.key)}"] [data-part="foot"] [data-action="remove"]`)?.focus());
  }

  /** One labelled row: the label dim at the left, its lines, and at the right its link or
   * `Change folder`. A row with an `href` draws its line as a link there, in a new tab. */
  #openedRow(project: Listed, item: OpenedRow) {
    const link = item.link;
    if (item.href !== undefined) {
      return html`<div class="orow" data-label=${item.label}><span class="ok">${item.label}</span>
        <div class="ol">${item.lines.map((one) => html`<p><a class="out" href=${item.href} target="_blank"
          rel="noopener noreferrer" data-action="github">${one.parts.map((part) => part.text).join(JOIN)}</a></p>`)}</div>
      </div>`;
    }
    return html`<div class="orow" data-label=${item.label}><span class="ok">${item.label}</span>
      <div class="ol">${item.lines.map((one) => html`<p class=${one.dim ? "d" : ""}>${one.parts.map((part, n) =>
        part.heavy ? html`${n > 0 ? html`<span class="d">${JOIN}</span>` : ""}<strong>${part.text}</strong>`
          : n > 0 ? html`<span class="d">${JOIN}${part.text}</span>` : part.text)}</p>`)}</div>
      ${link !== null ? this.#pageLink(link.module, link.text, link.route)
        : item.changeFolder ? html`<button type="button" class="oa fix" data-action="change-folder"
          @click=${() => this.#editOpen(project)}>${CHANGE_FOLDER}</button>` : nothing}
    </div>`;
  }

  updated(): void {
    if (this.#scrollTo !== null) {
      const target = this.#open === null ? null
        : this.renderRoot.querySelector(`moxi-ui-row[data-key="${CSS.escape(this.#open)}"]`);
      this.#scrollTo = null;
      target?.scrollIntoView({ block: "nearest" });
    }
    const panel = this.renderRoot.querySelector<HTMLElement>("moxi-projects-panel");
    this.toggleAttribute("data-side", panel !== null && !panel.hidden);
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, ProjectsPage);
