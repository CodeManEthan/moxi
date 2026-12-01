// <moxi-loadout-page route="...">: loadout's panel. Under the shell's top line, from top to
// bottom, each group with its label in the left column:
//
// - `This page`, only while the harness homes' note is set: the page's acts are off, and
//   each act shows as the command the user would type, with `Copy`.
// - `Placed`: the verdict, then each problem in three lines (what, where, the fix and its
//   act), then the counts per harness; with nothing needing the user, the counts sit at the
//   verdict's right.
// - `Folder`: the loadout folder, its files git hasn't committed, and `Settings › loadout`.
// - `Your items`, a group per module whose skills it took over, then each project
//   section: one row per item and a column per harness of the harness table, each row
//   with `Open`; past twelve items a section folds by kind, and a kind opens in place with
//   its items. The global file is Your items' last row.
// - `Not listed`: each skill or agent file in the folder that no section lists, with Add,
//   which opens in place with its section picker and `Add and place`; and Add by name,
//   always, under an opened Add or at the group's foot.
// - The dim foot lines: the view's notes, why the folder can't be read, and the line for an
//   address whose item is gone.
//
// At `project/<key>` the page is filtered to what sessions in that project load: under a
// line naming the project (a menu of every project) with `All of loadout` at its right,
// Placed counts only the project's section and Your items, then the project's section
// (`<n> of its own`, with a link to the project on the Projects page), `Yours too` (Your
// items) and the skills modules took over. Folder and Not listed are hidden. The page reads
// `/api/projects` for it, and shows all of loadout with a dim line while projects can't say
// which projects there are.
//
// One thing is open at a time: an item (its From line, a line per harness with its act,
// Remove), a kind, the global file (its mode, its files, Turn off and its confirm), Add, or
// Replace's confirm, in place under its problem or harness line, which reads
// `/api/replace-preview` as it opens and closes once its job ends. The page writes what is
// open into its address with `history.replaceState`.
//
// It places what the models (`placed-model.ts`, `items-model.ts`, `opened-model.ts`,
// `job-model.ts`, `frame-model.ts`) return; every word comes from there. No accent and no
// warning colour: a problem rises by its order and weight 600.
//
// It reads `/api/view` and `/api/folder` when it opens, when its tab is shown again, every
// 60 seconds while shown, and after a job ends. An act runs as a page job: the page sends
// it, follows the job's status path, and keeps every act's control off while one runs. One
// dim line under the act names the command and how it ended, with `Show` for the job's
// lines and rows not fine, and what the job kept with the way back, open; it stays until
// the next act ends. The page keeps the job's path in the tab's `sessionStorage` until the
// job ends, so after a reload it follows the job again. When a job ends the page reads
// again and sends `CHANGED` on the document, so every loadout component reads again too.

import { css, html, LitElement, nothing } from "lit";
import { repeat } from "lit/directives/repeat.js";
import {
  api, confirmRun, gateway, inWindow, listKeys, navigate, popOut, times, toast, WaitClock,
} from "/m/ui/client.js";
import type { FrameElement, ListKeys, SheetLine, TabEvent } from "/m/ui/client.js";

import {
  CHANGED, Feed, parseItem, parseItems, parseJob, parseKeptLines, parseProjects, parseReplacePreview, parseSourceDir,
} from "./feed.ts";
import type {
  ItemDetail, ItemsRead, Job, KeptLines, Projects, ReplacePreview, SourceDir, View, ViewRow,
} from "./feed.ts";
import { addAct, commandOf, globalOffAct, installAct, jobId, replaceAct } from "./acts-model.ts";
import { ADD_KINDS, ADD_NOTE, BY_NAME, harnessPicker, notListed, pickerOf } from "./add-model.ts";
import type { HarnessOption, NotListedRow, Picker } from "./add-model.ts";
import { confirmView, replaceRows } from "./confirm-model.ts";
import type { PageAct } from "./acts-model.ts";
import {
  ALL_OF_LOADOUT, closed, filteredView, goneLine, goneLineOf, itemAddress, NOTHING_OPEN, openKind, opensItem, parseRoute,
  narrowed, pathToWrite, PROJECT_LABEL, PROJECT_LINK, projectChoices, routeOf, sameAddress, sectionsFor,
  unfilteredLine,
} from "./address-model.ts";
import type { Address, FilteredView } from "./address-model.ts";
import {
  actCommand, COPIED, COPIED_MS, COPY, emptyGlobal, emptyLines, failedLine, fixLine, folderView, footLines,
  GLOBAL_PLACE, GONE, INSTALL_ALL_PLACE, itemPlace, jobPlace, noteGroup, pageState, parseShownOnly, PLACED_PLACE,
  problemPlace, READING, READING_AFTER_MS, REFRESH_MS, SETTINGS_LINK, SETTINGS_ROUTE,
} from "./frame-model.ts";
import { itemsView, scopeOf } from "./items-model.ts";
import type { CellView, GlobalRow, GroupView, ItemRow, KindRow, Tone } from "./items-model.ts";
import { followLine, keptLines, showView } from "./job-model.ts";
import type { Unfollowed } from "./job-model.ts";
import { fromParts, openedGlobal, openedItem, replaceArgv } from "./opened-model.ts";
import type { HarnessLine, OpenedGlobal, OpenedItem } from "./opened-model.ts";
import { INSTALL_ALL, placedView, problemsOf } from "./placed-model.ts";
import type { PlacedView, Problem, ProblemAct } from "./placed-model.ts";
import { harnessWord, kindFolded, kindWord } from "./words.ts";
import { jobRefusal, parseKept, startedOf } from "./views.ts";
import type { Kept } from "./views.ts";
import { shelf } from "./shelf-model.ts";
import type { ShelfRow, ShelfSort } from "./shelf-model.ts";

const TAG = "moxi-loadout-page";

/** How often a running job is read. */
const JOB_POLL_MS = 1000;
/** After this many failed reads in a row the page stops reading a job. */
const JOB_TRIES = 5;
/** The `sessionStorage` key of the job the page follows. */
const KEPT = "moxi-loadout-job";

/** Keeps `job` as the one the tab follows, or forgets it. Without storage, the page
 * follows a job only while it stays open. */
function keep(job: Kept | null): void {
  try {
    if (job === null) sessionStorage.removeItem(KEPT);
    else sessionStorage.setItem(KEPT, JSON.stringify(job));
  } catch {
    // Storage is off or full.
  }
}

/** The job the tab follows, if one is kept. */
function kept(): Kept | null {
  try {
    return parseKept(sessionStorage.getItem(KEPT));
  } catch {
    return null;
  }
}

/** One act the page sent: the command it runs, where on the page it was pressed, and its
 * job as last read; or why it didn't start. */
interface Sent {
  act?: PageAct;
  command: string;
  place: string | null;
  job: Job | null;
  stopped: Unfollowed;
  /** Why the act didn't start; null once it did. */
  said: string | null;
  /** What the page opens once the job ends, if what was open when it was sent (`from`)
   * is open still: Replace's confirm and Add close. */
  from: Address;
  after: Address | null;
}

/** The foot line for an address whose thing is gone, and the address the page wrote in its
 * place. The shell may place the page again for that address, as a new element; the line
 * stays on it until the user opens something or an act ends. */
let goneHeld: { at: Address; line: string } | null = null;

/** A fresh job id for one press. */
const freshJob = (): string => jobId(crypto.getRandomValues(new Uint8Array(16)));

/** The place of Add's line under its act, while Add is open. */
const ADD_PLACE = "add";

const TONES: Record<Tone, string> = { plain: "", dim: "d", heavy: "h" };

// The Sessions page's groups at its width: a dim label at the left, text tokens only.
const STYLES = css`
  :host { display: block; min-width: 0; max-width: 680px; margin: 0 auto; padding: 4px 0 16px;
          color: var(--moxi-text); font-family: var(--moxi-font-sans); font-size: 14px; line-height: 20px; }
  /* The accent is the focus ring alone, drawn only on a focused piece. */
  * { box-sizing: border-box; outline-color: var(--moxi-accent); }
  p { margin: 0; overflow-wrap: anywhere; }
  button { font: inherit; color: inherit; background: none; border: 0; padding: 0; margin: 0; cursor: pointer;
           text-align: left; }
  button:disabled { cursor: not-allowed; color: var(--moxi-text-dim); }
  a { color: inherit; text-decoration: none; }
  :focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: 2px; }
  code { font: 12px/18px var(--moxi-font-mono); color: var(--moxi-text); overflow-wrap: anywhere; }
  pre { font: 12px/18px var(--moxi-font-mono); color: var(--moxi-text); margin: 6px 0 2px; padding: 7px 10px;
        border: 1px solid var(--moxi-border); border-radius: 7px; white-space: pre; overflow-x: auto; }
  .d, .dim { color: var(--moxi-text-dim); }
  .h { font-weight: 600; }

  .waiting { padding: 12px 2px 0; color: var(--moxi-text-dim); }
  .grps { margin-top: 16px; border-top: 1px solid var(--moxi-border); }
  .grp { display: grid; grid-template-columns: 96px minmax(0, 1fr); border-bottom: 1px solid var(--moxi-border);
         padding: 12px 2px; }
  .grp .gk { color: var(--moxi-text-dim); }
  .grp .gk .n { display: block; font-size: 13px; line-height: 18px; }
  .grp .gl { grid-column: 2; min-width: 0; }

  .line { display: flex; justify-content: space-between; align-items: baseline; gap: 14px; min-width: 0; }
  .line > :first-child { min-width: 0; overflow-wrap: anywhere; }
  .line > .r { flex: none; text-align: right; }
  .sm { font-size: 13px; line-height: 18px; }
  .act { flex: none; font-size: 13px; line-height: 18px; color: var(--moxi-text); }
  .act.d { color: var(--moxi-text-dim); }

  .prob { padding-top: 14px; }
  .prob .l1 b { font-weight: 600; }
  .counts { padding-top: 14px; }
  .cmd { display: flex; justify-content: space-between; align-items: baseline; gap: 14px; padding-top: 2px; }

  /* A line with a name and its act at the right (Not listed). In the item grid, as drawn:
     the name, a 94 px column per harness (--h of them), then Open in 44 px, a line every
     34 px. The kind word wraps whole, never inside itself. */
  .ir { display: flex; align-items: baseline; gap: 12px; padding: 7px 0; }
  .grid .ir { display: grid; grid-template-columns: minmax(0, 1fr) repeat(var(--h, 3), 94px) 44px; gap: 0; }
  .ir.hd { color: var(--moxi-text-dim); font-size: 13px; line-height: 18px; padding: 0 0 4px; }
  .ir .nm { flex: 1 1 auto; min-width: 0; overflow-wrap: anywhere; }
  .ir .nm .k { display: inline-block; margin-left: 8px; overflow-wrap: normal; }
  .ir .c { flex: 0 0 94px; min-width: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .ir .c.k { font-variant-numeric: tabular-nums; }
  .ir .o { flex: 0 0 44px; text-align: right; font-size: 13px; line-height: 18px; color: var(--moxi-text-dim); }
  .two { margin-top: -7px; padding-bottom: 7px; font-size: 13px; line-height: 18px; }
  .kopen { border-top: 1px solid var(--moxi-border); border-bottom: 1px solid var(--moxi-border); margin: 3px 0 5px;
           padding: 2px 0 3px; }

  /* An opened item or global file, under its row. */
  .det { margin: 5px 0 6px; padding: 8px 0 10px; border-top: 1px solid var(--moxi-border);
         border-bottom: 1px solid var(--moxi-border); font-size: 13px; line-height: 18px; }
  .det .r { display: grid; grid-template-columns: 92px minmax(0, 1fr) auto; gap: 0 14px; padding: 3px 0;
            align-items: baseline; }
  .det .r .k { color: var(--moxi-text-dim); }
  .det .r .f { min-width: 0; overflow-wrap: anywhere; }
  .det .r .f .sub { display: block; color: var(--moxi-text-dim); }
  .det .r .x { color: var(--moxi-text-dim); }
  .det .r .x.act { color: var(--moxi-text); }
  .det .r .f .cmd { padding-top: 4px; }
  .det .foot { display: flex; flex-wrap: wrap; gap: 4px 18px; padding: 9px 0 0 106px; }
  .det .foot + .foot { padding-top: 4px; }
  .det .foot .cmd { flex-basis: 100%; }
  .tri { display: inline-flex; flex-wrap: wrap; margin: -5px 0 -5px -8px; }
  .tri > * { padding: 5px 7px; border: 1px solid transparent; border-radius: 6px; color: var(--moxi-text-dim);
             white-space: nowrap; }
  .tri > .s { color: var(--moxi-text); border-color: var(--moxi-border); }
  .cf { margin: 9px 0 4px; border-top: 1px solid var(--moxi-border); padding-top: 10px; font-size: 14px; line-height: 20px; }
  .cf.in { margin: 10px 0 2px 106px; }
  .cf.plain { border-top: 0; padding-top: 4px; }
  .cf .cr { display: grid; grid-template-columns: 76px minmax(0, 1fr); font-size: 13px; line-height: 18px; padding: 3px 0; }
  .cf .cr .k { color: var(--moxi-text-dim); }
  .cf .cr > span { min-width: 0; overflow-wrap: anywhere; }
  .cf .cap { display: block; margin-top: 2px; }
  .pick { font: inherit; color: var(--moxi-text); background: none; border: 1px solid var(--moxi-border);
          border-radius: 7px; padding: 3px 9px; max-width: 100%; }
  .ir .o.add { color: var(--moxi-text); }
  .byname { padding: 4px 0; }
  .ir + .byname { padding-top: 6px; }
  .cf .q { font-size: 14px; line-height: 20px; font-weight: 600; padding-bottom: 4px; }
  .cf .btns { display: flex; gap: 18px; align-items: center; padding: 10px 0 2px; }
  .btn { font-size: 14px; line-height: 20px; color: var(--moxi-text); border: 1px solid var(--moxi-border);
         border-radius: 7px; padding: 5px 13px; }
  .lnk { font-size: 14px; line-height: 20px; color: var(--moxi-text-dim); }

  /* The line under an act once its job ends, what it kept, and what Show opens. */
  .job { padding-top: 6px; font-size: 13px; line-height: 18px; color: var(--moxi-text-dim); }
  .job .line { gap: 18px; }
  .job .kept { padding-top: 4px; }
  .job .kept .back { padding-top: 2px; }
  .job .more { padding: 4px 0 0 12px; }
  .job .more .p + .p { padding-top: 4px; }
  .job .more .p .w { font-weight: 600; color: var(--moxi-text); }

  .quietline { font-size: 22px; line-height: 32px; text-align: center; letter-spacing: -0.005em; padding: 120px 0 14px; }
  .first { color: var(--moxi-text-dim); line-height: 1.6; text-align: center; }
  .first p { max-width: 520px; margin: 0 auto; }
  .first + .grps { margin-top: 40px; }
  .foot { font-size: 13px; line-height: 18px; padding: 12px 2px 0; color: var(--moxi-text-dim); overflow-wrap: anywhere; }

  /* The filtered view's line: the project, its menu, and All of loadout at the right. */
  .filt { position: relative; display: flex; flex-wrap: wrap; justify-content: space-between; gap: 4px 14px;
          margin-top: 12px; padding: 0 2px; font-size: 14px; line-height: 20px; color: var(--moxi-text-dim); }
  .filt .fl { display: flex; flex-wrap: wrap; row-gap: 4px; min-width: 0; }
  .filt .k { margin-right: 8px; }
  .filt .sep { margin: 0 12px; }
  .filt button.set { color: var(--moxi-text); white-space: nowrap; }
  .filt .v { position: relative; top: 1px; margin-left: 6px; font-size: 15px; line-height: 0; color: var(--moxi-text-dim); }
  .filt + .grps { margin-top: 16px; }
  .anchor { position: relative; display: inline-block; }
  .menu { position: absolute; z-index: 2; left: 0; top: calc(100% + 8px); width: max-content; min-width: 240px;
          max-width: min(400px, calc(100vw - 32px)); padding: 6px 0; border: 1px solid var(--moxi-border-strong);
          border-radius: 10px; background: var(--moxi-bg); color: var(--moxi-text); white-space: normal; }
  .menu button.it { display: grid; grid-template-columns: 20px 1fr auto; align-items: baseline; width: 100%;
                    padding: 7px 14px; overflow-wrap: anywhere; }
  .menu button.it:hover { background: var(--moxi-bg-hover); }
  .menu .t { padding-left: 16px; color: var(--moxi-text-dim); }
  .grp .gk .pl { display: block; font-size: 13px; line-height: 18px; }

  @media (max-width: 720px) {
    :host { padding-top: 10px; }
    .grp { display: block; padding: 8px 0 10px; }
    .grp .gk { padding-bottom: 6px; font-size: 13px; }
    .grp .gk .n { display: inline; margin-left: 8px; }
    .grp .gk .pl { display: inline; margin-left: 8px; }
    .ir { gap: 8px; }
    /* Narrow, an item's name takes its own line, so no word of it breaks, and the cells
       share the line under it; the head row keeps only the harnesses. */
    .grid .ir { display: flex; flex-wrap: wrap; gap: 2px 8px; }
    .grid .ir .nm { flex: 1 0 100%; }
    .grid .ir.hd .nm { display: none; }
    .grid .ir .c { flex: 1 1 0; font-size: 13px; }
    .det .r { grid-template-columns: 76px minmax(0, 1fr) auto; gap: 0 10px; }
    .det .foot { padding-left: 86px; }
    .cf.in { margin-left: 0; }
    .quietline { padding-top: 60px; }
  }

  /* Shelf. The frame owns the list/pane split; these rules only lay out the list and the
     document it reads. */
  :host { max-width: none; margin: 0; }
  .shelf-list { min-width: 0; padding: 2px 0 24px; }
  .tools { display: flex; align-items: center; gap: 9px; margin: 8px 0 14px; min-width: 0; }
  .find { flex: 1 1 220px; min-width: 90px; max-width: 360px; font: inherit; color: var(--moxi-text);
          background: var(--moxi-bg); border: 1px solid var(--moxi-border); border-radius: 7px; padding: 5px 9px; }
  .tool { flex: none; font-size: 13px; color: var(--moxi-text-dim); border: 1px solid var(--moxi-border);
          border-radius: 7px; padding: 5px 9px; background: var(--moxi-bg); }
  button.tool { color: var(--moxi-text); }
  .tools .add { margin-left: auto; }
  .legend { margin: -7px 0 15px; font-size: 13px; color: var(--moxi-text-dim); }
  .needs { margin: 0 0 18px; padding-bottom: 13px; border-bottom: 1px solid var(--moxi-border); }
  .section-head { display: flex; justify-content: space-between; align-items: baseline; gap: 12px;
                  margin: 18px 0 7px; }
  .section-head h2 { margin: 0; font-size: 14px; line-height: 20px; font-weight: 600; }
  .section-head .sub { margin-left: 8px; font-weight: 400; color: var(--moxi-text-dim); }
  .section-head a { font-size: 13px; color: var(--moxi-text-dim); }
  .shelf-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 1px 16px; }
  moxi-ui-frame[open] .shelf-grid { grid-template-columns: minmax(0, 1fr); }
  .shelf-row { display: block; width: 100%; min-width: 0; padding: 9px 8px; border-radius: 7px;
               text-align: left; color: var(--moxi-text); }
  .shelf-row:hover { background: var(--moxi-bg-hover); }
  .shelf-row[aria-current="true"] { background: var(--moxi-selected-bg); color: var(--moxi-selected-text); }
  .shelf-row.dimmed { opacity: .48; }
  .row-top { display: flex; justify-content: space-between; gap: 10px; min-width: 0; }
  .row-name { min-width: 0; overflow-wrap: anywhere; font-weight: 600; }
  .row-kind { margin-left: 7px; font-size: 12px; font-weight: 400; color: var(--moxi-text-dim); }
  .row-desc { display: block; margin-top: 1px; font-size: 13px; line-height: 18px; color: var(--moxi-text-dim);
              overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .row-meta { display: block; margin-top: 2px; font-size: 12px; line-height: 17px; color: var(--moxi-text-dim); }
  .row-meta span + span::before { content: " · "; }
  .kept-line { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 12px; margin-top: 8px;
               font-size: 13px; }
  .kept-line code { display: block; color: var(--moxi-text-dim); }
  .keys { margin-top: 18px; font-size: 12px; color: var(--moxi-text-dim); }
  .pane-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; margin-bottom: 12px; }
  .pane-head h2 { margin: 0; font-size: 20px; line-height: 26px; }
  .pane-acts { display: flex; flex: none; gap: 12px; font-size: 13px; }
  .facts { margin: -7px 0 16px; font-size: 13px; color: var(--moxi-text-dim); }
  .pane h3 { margin: 20px 0 7px; font-size: 14px; line-height: 20px; }
  .lane { display: grid; grid-template-columns: 100px minmax(0, 1fr); gap: 4px 12px; padding: 8px 0;
          border-top: 1px solid var(--moxi-border); font-size: 13px; }
  .lane .harness { font-weight: 600; }
  .lane .lane-main { min-width: 0; }
  .loss { display: block; color: var(--moxi-text-dim); }
  .reader { margin-top: 14px; }
  .files, .changes { font-size: 13px; color: var(--moxi-text-dim); }
  .files li, .changes li { margin: 3px 0; }
  .empty-shelf { padding: 18px 8px; color: var(--moxi-text-dim); }
  @media (max-width: 720px) {
    .shelf-grid { grid-template-columns: minmax(0, 1fr); }
    .tools { flex-wrap: wrap; }
    .tools .sort { display: none; }
    .pane-head { margin-top: 4px; }
  }
`;

export class LoadoutPage extends LitElement {
  static styles = STYLES;

  static properties = {
    route: { type: String },
  };

  route = "";

  #view: Feed<View> | null = null;
  #dir: Feed<SourceDir> | null = null;
  #facts: Feed<ItemsRead> | null = null;
  #keptLines: Feed<KeptLines> | null = null;
  #detail: { key: string; feed: Feed<ItemDetail> } | null = null;
  #keys: ListKeys | null = null;
  #find = "";
  #sort: ShelfSort = "az";
  /** The first read's wait, for its `Reading…`. */
  #waited = new WaitClock(READING_AFTER_MS);

  /** What is open, and the dim foot line for an address whose item is gone. */
  #at: Address = NOTHING_OPEN;
  /** The project the page is filtered to, from a `project/<key>` address; while set, the
   * page's address with nothing else open is that one. */
  #filter: string | null = null;
  /** The filter line's project menu is open. */
  #menu = false;
  #goneSaid: string | null = null;
  /** The address came from the route and the view hasn't been read against it yet. */
  #fromRoute = false;
  /** The opened global file's files whose diff `Show` opened, by harness. */
  #diffs = new Set<string>();
  /** The item Replace's confirm was opened from, drawn open around it; null when it was
   * opened from Placed or its address. */
  #replaceItem: Address | null = null;
  /** The preview the open confirm reads, by its address's route. */
  #preview: { route: string; feed: Feed<ReplacePreview> } | null = null;
  /** The confirm draws its whole diff. */
  #wholeDiff = false;
  /** `/api/projects`, read each time Add opens. */
  #projects: Feed<Projects> | null = null;
  /** Add's choices: the section (the picker's value), the harness (`For`'s value, empty for
   * every harness), and by name its kind and name. */
  #addTo = "";
  #addFor = "";
  #addKind: string = ADD_KINDS[0];
  #addName = "";

  /** The job the page follows, and whether it has ended. */
  #job: Feed<Job> | null = null;
  #jobEnded = true;
  #jobFails = 0;
  #jobTimer: ReturnType<typeof setTimeout> | undefined;
  /** An act is being sent. */
  #sending = false;
  /** The act whose job runs, and the last act that ended (or didn't start). */
  #running: Sent | null = null;
  #last: Sent | null = null;
  /** `Show` is open under the last act's line. */
  #showing = false;

  /** Which copy act reads `Copied`. */
  #copied: string | null = null;
  #copyTimer: ReturnType<typeof setTimeout> | undefined;
  #refreshTimer: ReturnType<typeof setInterval> | undefined;

  #shown = (): void => {
    if (document.visibilityState === "visible") this.#readAll();
  };

  /** A press outside the open project menu closes it. */
  #outside = (event: Event): void => {
    if (!this.#menu) return;
    const inside = event.composedPath().some((node) => node instanceof Element && node.classList.contains("anchor"));
    if (!inside) {
      this.#menu = false;
      this.requestUpdate();
    }
  };

  connectedCallback(): void {
    super.connectedCallback();
    this.#waited.start(() => this.requestUpdate());
    const changed = (): void => this.requestUpdate();
    this.#view = new Feed<View>(() => api("loadout", "api/view"), parseShownOnly, changed);
    this.#dir = new Feed<SourceDir>(() => api("loadout", "api/folder"), parseSourceDir, changed);
    this.#facts = new Feed<ItemsRead>(() => api("loadout", "api/items"), parseItems, changed);
    this.#keptLines = new Feed<KeptLines>(() => api("loadout", "api/kept"), parseKeptLines, changed);
    this.#keys = listKeys({
      next: () => this.#moveRow(1), previous: () => this.#moveRow(-1),
      read: () => this.#pressRow(), popOut: () => this.#popCurrent(),
      find: () => this.renderRoot.querySelector<HTMLInputElement>(".find")?.focus(),
      close: () => this.#frame()?.requestClose(),
    });
    this.#readAll();
    document.addEventListener("visibilitychange", this.#shown);
    document.addEventListener("click", this.#outside);
    this.#refreshTimer = setInterval(() => {
      if (document.visibilityState === "visible") this.#readAll();
    }, REFRESH_MS);
    const job = kept();
    if (job !== null) {
      this.#running = { command: job.label, place: job.anchor, job: null, stopped: null, said: null,
                        from: NOTHING_OPEN, after: null };
      this.#follow(job.path);
    }
  }

  disconnectedCallback(): void {
    super.disconnectedCallback();
    for (const feed of [this.#view, this.#dir, this.#facts, this.#keptLines, this.#detail?.feed,
      this.#job, this.#projects, this.#preview?.feed]) feed?.close();
    this.#preview = null;
    this.#projects = null;
    this.#view = this.#dir = null;
    this.#facts = this.#keptLines = null;
    this.#detail = null;
    this.#keys?.stop();
    this.#keys = null;
    this.#job = null;
    clearTimeout(this.#jobTimer);
    clearTimeout(this.#copyTimer);
    this.#waited.stop();
    clearInterval(this.#refreshTimer);
    document.removeEventListener("visibilitychange", this.#shown);
    document.removeEventListener("click", this.#outside);
  }

  protected willUpdate(changed: Map<PropertyKey, unknown>): void {
    if (changed.has("route")) {
      const address = parseRoute(this.route);
      // The address the page wrote for a gone one, given back: its line stays.
      this.#goneSaid = goneHeld !== null && sameAddress(address, goneHeld.at) ? goneHeld.line : null;
      this.#fromRoute = true;
      this.#filter = address.piece === "project" ? address.key : null;
      this.#menu = false;
      if (this.#filter !== null) this.#readProjects();
      this.#setAt(address);
      this.#replaceItem = null;
    }
    // A filtered view's project is judged once projects is read and says which there are.
    const listed = this.#listedProjects();
    const read = this.#view?.value ?? null;
    if (this.#filter !== null && listed !== null && read !== null) {
      const gone = goneLine({ piece: "project", key: this.#filter }, read, [], null, listed);
      if (gone !== null) {
        this.#filter = null;
        this.#setAt(this.#at.piece === "project" ? NOTHING_OPEN : this.#at);
        this.#sayGone(gone);
      }
    }
    // An address whose item is gone opens the page with nothing open, and says so; an
    // item that goes while it is open (a Remove) just closes.
    const view = this.#view?.value ?? null;
    const dir = this.#dir?.value ?? null;
    if (view !== null && this.#at.piece === "replace") {
      const at = this.#at;
      const named = /^([a-z]+):([^@]+)@/.exec(at.id);
      if (named !== null && named[1] === "global") {
        this.#setAt({ piece: "global", ...(at.show === undefined ? {} : { show: at.show }),
          ...(at.only === undefined ? {} : { only: at.only }) });
      } else if (named !== null && view.items.some((item) => item.scope === at.section
          && item.kind === named[1] && item.name === named[2])) {
        this.#setAt({ piece: "item", section: at.section, kind: named[1], name: named[2],
          ...(at.show === undefined ? {} : { show: at.show }),
          ...(at.only === undefined ? {} : { only: at.only }) });
      }
    }
    if (view !== null) {
      const invalidShow = this.#at.show !== undefined && !view.harnesses.includes(this.#at.show);
      const invalidAs = this.#at.as !== undefined && (!view.harnesses.includes(this.#at.as)
        || (this.#at.piece !== "item" && this.#at.piece !== "global"));
      if (invalidShow || invalidAs || this.#at.only === "unused") {
        const clean = { ...this.#at };
        if (invalidShow) delete clean.show;
        if (invalidAs) delete clean.as;
        if (clean.only === "unused") delete clean.only;
        this.#setAt(clean);
      }
    }
    // Add on a file is judged once the folder is read.
    const waits = this.#at.piece === "add" && this.#at.kind !== null && dir === null;
    if (view !== null && view.problem === null && !waits) {
      const unlisted = dir === null ? null : new Set(notListed(dir, view).map((row) => row.key));
      const gone = goneLineOf(this.#at, view, problemsOf(view), unlisted);
      if (gone !== null) {
        this.#setAt(NOTHING_OPEN);
        if (this.#fromRoute) this.#sayGone(gone);
      }
      this.#fromRoute = false;
    }
  }

  protected updated(): void {
    if (this.#paneOpen()) this.#frame()?.show();
  }

  /** Shows `line` at the foot for the address just left, gone, and holds it for the
   * address written in its place. */
  #sayGone(line: string): void {
    this.#goneSaid = line;
    goneHeld = { at: this.#at, line };
  }

  #readAll(): void {
    void this.#view?.refresh();
    void this.#dir?.refresh();
    void this.#facts?.refresh();
    void this.#keptLines?.refresh();
    void this.#detail?.feed.refresh();
    if (this.#filter !== null) void this.#projects?.refresh();
  }

  /** The projects `/api/projects` lists, once it has said which there are (none when
   * projects isn't installed); null while it isn't read, or can't say (busy, unreadable). */
  #listedProjects(): Projects["projects"] | null {
    const projects = this.#projects?.value ?? null;
    if (projects === null) return null;
    return projects.cause === null || projects.cause === "absent" ? projects.projects : null;
  }

  /** Why the filtered view can't be drawn now: the page then shows all of loadout. */
  #unfilteredWhy(): string | null {
    const feed = this.#projects;
    if (this.#filter === null || feed === null || this.#listedProjects() !== null) return null;
    const cause = feed.value?.cause ?? (feed.failure !== null ? "unreadable" : null);
    return cause === null ? null : unfilteredLine(this.#filter, cause);
  }

  /** Whether an act is on its way or its job runs: every act's control is off then. */
  get #busy(): boolean {
    return this.#sending || !this.#jobEnded;
  }

  // -- what is open ----------------------------------------------------------------------

  /** With the page filtered, nothing open is the filtered view's address. */
  #rest(address: Address): Address {
    const options = {
      ...(address.show === undefined && this.#at.show !== undefined ? { show: this.#at.show } : {}),
      ...(address.only === undefined && this.#at.only !== undefined ? { only: this.#at.only } : {}),
    };
    const opened = address.piece === "page" && this.#filter !== null
      ? { piece: "project" as const, key: this.#filter } : address;
    return { ...opened, ...options };
  }

  /** Opens `address`, closing what was open, and writes it as the browser's address. */
  #open(address: Address): void {
    address = this.#rest(address);
    if (sameAddress(address, this.#at)) return;
    this.#goneSaid = null;
    goneHeld = null;
    this.#fromRoute = false;
    this.#setAt(address);
    this.requestUpdate();
  }

  #setAt(address: Address): void {
    address = this.#rest(address);
    if (!sameAddress(address, this.#at)) {
      this.#diffs = new Set();
      this.#wholeDiff = false;
      this.#preview?.feed.close();
      this.#preview = null;
      this.#addTo = "";
      this.#addFor = "";
      this.#addName = "";
      this.#addKind = ADD_KINDS[0];
      if (address.piece !== "replace") this.#replaceItem = null;
      if (address.piece === "add") this.#readProjects();
    }
    this.#at = address;
    const path = pathToWrite(address, location.pathname);
    if (path !== null) history.replaceState(history.state, "", path);
  }

  #frame(): FrameElement | null {
    return this.renderRoot.querySelector<FrameElement>("moxi-ui-frame");
  }

  #paneOpen(): boolean {
    return ["item", "global", "stray", "add", "replace"].includes(this.#at.piece);
  }

  #rows(): HTMLButtonElement[] {
    return [...this.renderRoot.querySelectorAll<HTMLButtonElement>("button[data-shelf-row]")];
  }

  #active(): Element | null {
    return this.renderRoot instanceof ShadowRoot ? this.renderRoot.activeElement : document.activeElement;
  }

  #moveRow(by: number): void {
    const rows = this.#rows();
    if (rows.length === 0) return;
    const active = rows.indexOf(this.#active() as HTMLButtonElement);
    rows[(active < 0 ? (by > 0 ? 0 : rows.length - 1) : (active + by + rows.length) % rows.length)].focus();
  }

  #pressRow(): void {
    const row = this.#active();
    if (row instanceof HTMLButtonElement && row.hasAttribute("data-shelf-row")) row.click();
  }

  #popCurrent(): void {
    if (!this.#paneOpen() || this.#at.piece === "add" || this.#at.piece === "replace") return;
    popOut("loadout", routeOf(this.#at));
  }

  #openPane(address: Address, from?: Element | null): void {
    this.#open(address);
    void this.updateComplete.then(() => this.#frame()?.show(from ?? null));
  }

  #readAs(harness: string): void {
    this.#open({ ...this.#at, as: harness });
  }

  #detailOf(address: Address): Feed<ItemDetail> | null {
    let section: string;
    let kind: string;
    let name: string;
    if (address.piece === "item") ({ section, kind, name } = address);
    else if (address.piece === "global") [section, kind, name] = ["user", "global", "global"];
    else if (address.piece === "stray") {
      const stray = this.#facts?.value?.strays.find((one) => one.harness === address.harness && one.name === address.name);
      if (stray === undefined) return null;
      [section, kind, name] = [`stray:${address.harness}`, stray.kind, stray.name];
    } else return null;
    const key = JSON.stringify([section, kind, name]);
    if (this.#detail?.key !== key) {
      this.#detail?.feed.close();
      const query = new URLSearchParams({ section, kind, name });
      const feed = new Feed<ItemDetail>(() => api("loadout", `api/item?${query}`), parseItem,
        () => this.requestUpdate());
      this.#detail = { key, feed };
      void feed.refresh();
    }
    return this.#detail.feed;
  }

  /** The preview the confirm at `address` reads, read once as it opens. */
  #previewOf(section: string, id: string): Feed<ReplacePreview> {
    const route = `${section}\n${id}`;
    if (this.#preview === null || this.#preview.route !== route) {
      this.#preview?.feed.close();
      const path = `api/replace-preview?id=${encodeURIComponent(id)}&section=${encodeURIComponent(section)}`;
      const feed = new Feed<ReplacePreview>(() => api("loadout", path), parseReplacePreview, () => this.requestUpdate());
      this.#preview = { route, feed };
      void feed.refresh();
    }
    return this.#preview.feed;
  }

  #readProjects(): void {
    if (this.#projects === null) {
      this.#projects = new Feed<Projects>(() => api("loadout", "api/projects"), parseProjects, () => this.requestUpdate());
    }
    void this.#projects.refresh();
  }

  // -- acts ------------------------------------------------------------------------------

  async #act(act: PageAct, place: string | null, after: Address | null = null): Promise<void> {
    if (this.#busy) return;
    this.#sending = true;
    const command = commandOf(act.argv);
    this.requestUpdate();
    try {
      const answer = await api("loadout", act.path, act.body);
      const started = startedOf(answer.status, answer.data);
      if (started.kind === "job") {
        this.#running = { act, command, place, job: null, stopped: null, said: null, from: this.#at, after };
        keep({ path: started.path, label: command, anchor: place });
        this.#follow(started.path);
      } else {
        this.#last = { act, command, place, job: null, stopped: null, said: started.text, from: this.#at, after: null };
        this.#showing = false;
      }
    } finally {
      this.#sending = false;
      this.requestUpdate();
    }
  }

  /** Follows the job at status path `path` until it ends. */
  #follow(path: string): void {
    this.#job?.close();
    clearTimeout(this.#jobTimer);
    this.#jobEnded = false;
    this.#jobFails = 0;
    const feed: Feed<Job> = new Feed<Job>(() => api("loadout", path), parseJob, () => this.#jobRead(feed));
    this.#job = feed;
    void feed.refresh();
  }

  #jobRead(feed: Feed<Job>): void {
    if (feed !== this.#job || this.#jobEnded) return;
    this.#jobFails = feed.failure !== null ? this.#jobFails + 1 : 0;
    const running = this.#running;
    if (running !== null && feed.value !== null) running.job = feed.value;
    const state = feed.value?.state ?? "running";
    // A refused read (no such job) ends it; one that gave no answer may not have.
    const refusal = jobRefusal(feed.failure);
    const lost = feed.gone || this.#jobFails >= JOB_TRIES;
    if (state === "running" && !lost && refusal === null) {
      this.#jobTimer = setTimeout(() => { void feed.refresh(); }, JOB_POLL_MS);
    } else {
      this.#jobEnded = true;
      this.#goneSaid = null;
      goneHeld = null;
      // A job that may still run stays kept, so a reload tries it again.
      if (state !== "running" || refusal !== null) keep(null);
      if (running !== null) {
        if (state === "running") {
          running.stopped = refusal !== null ? { refused: refusal }
            : { lost: feed.failure?.why ?? (feed.gone ? "loadout went away" : "no answer") };
        }
        this.#last = running;
        this.#running = null;
        this.#showing = false;
        if (running.after !== null && sameAddress(this.#at, running.from)) this.#open(running.after);
        const ended = followLine(running.job, running.command, this.#view?.value ?? null, running.stopped);
        const inverse = this.#inverse(running.act);
        toast(ended.line, inverse !== null ? { label: "Undo", run: () => void this.#act(inverse, running.place) }
          : ended.hasMore ? { label: "Show", run: () => { this.#showing = true; this.requestUpdate(); } }
          : undefined);
      }
      this.#readAll();
      document.dispatchEvent(new CustomEvent(CHANGED));
    }
    this.requestUpdate();
  }

  #inverse(act: PageAct | undefined): PageAct | null {
    if (act === undefined || (act.path !== "api/enable" && act.path !== "api/disable")) return null;
    const on = act.path === "api/disable";
    const verb = on ? "enable" : "disable";
    return { path: `api/${verb}`, body: { ...act.body }, argv: [verb, ...act.argv.slice(1)] };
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

  #copyButton(what: string, text: string) {
    return html`<button type="button" class="act" data-action="copy" data-copy=${what}
      @click=${() => void this.#copy(what, text)}>${this.#copied === what ? COPIED : COPY}</button>`;
  }

  /** An act as the user would type it, with `Copy`, while the note is set. */
  #typed(argv: readonly string[], key: string) {
    const command = commandOf(argv);
    return html`<div class="cmd"><code data-line="command">${command}</code>${this.#copyButton(key, command)}</div>`;
  }

  // -- drawing -----------------------------------------------------------------------------

  render() {
    const feed = this.#view;
    if (feed === null) return nothing;
    let state = pageState(feed, this.#waited.waitedMs());
    // A filtered view waits for projects to say which there are, as the page waits for
    // its view.
    const projects = this.#projects;
    if ((state === "up" || state === "empty" || state === "problem") && this.#filter !== null && projects !== null
        && projects.value === null && projects.failure === null) {
      state = this.#waited.waitedMs() >= READING_AFTER_MS ? "reading" : "waiting";
    }
    if (state === "gone") return html`<p class="waiting" data-line="gone" role="status">${GONE}</p>`;
    if (state === "waiting") return nothing;
    if (state === "reading") return html`<p class="waiting" data-line="reading" role="status">${READING}</p>`;
    if (state === "failed") {
      return html`<p class="foot" data-line="failed" role="status">${failedLine(feed.failure?.why ?? "")}</p>`;
    }
    const view = feed.value!;
    const dir = this.#dir?.value ?? null;
    const typed = view.note !== null;
    const note = noteGroup(view);
    const notes = footLines(view, dir);
    if (feed.failure !== null) notes.push(failedLine(feed.failure.why));
    if (this.#facts?.failure !== null && this.#facts?.failure !== undefined) {
      notes.push(failedLine(this.#facts.failure.why));
    }
    if (this.#goneSaid !== null) notes.push(this.#goneSaid);
    const unfiltered = this.#unfilteredWhy();
    if (unfiltered !== null) notes.push(unfiltered);
    const listed = this.#listedProjects();
    const filtered = this.#filter !== null && listed !== null ? filteredView(this.#filter, listed, view) : null;
    const placed = state !== "up" ? null : filtered !== null ? filtered.placed : placedView(view);
    const problems = placed?.problems ?? [];
    const confirm = this.#at.piece === "replace" ? this.#confirmAt(view, problems, this.#at.section, this.#at.id) : null;
    const openAt = this.#at.piece === "item" ? this.#at : confirm?.item ?? null;
    const opened = openAt !== null && openAt.piece === "item"
      ? openedItem(view, openAt.section, openAt.kind, openAt.name) : null;
    const drawn = new Set<string>();
    for (const problem of placed?.problems ?? []) drawn.add(problemPlace(problem.key));
    if (placed !== null && placed.problems.length > 0) drawn.add(INSTALL_ALL_PLACE);
    if (opened !== null) drawn.add(itemPlace(JSON.stringify([opened.item.scope, opened.item.kind, opened.item.name])));
    if (state === "up" && this.#at.piece === "global") drawn.add(GLOBAL_PLACE);
    if (this.#at.piece === "add" && filtered === null) drawn.add(ADD_PLACE);
    // The last act's line stays until the next act ends; the running act's line takes its
    // place where both go to the same place.
    const places = new Map<string | null, Sent>();
    for (const sent of [this.#last, this.#running]) {
      if (sent !== null) places.set(jobPlace(sent.place, drawn, { placed: placed !== null }), sent);
    }
    const ctx: Ctx = { view, typed, opened, openAt, confirm, places };
    const shelfView = filtered === null ? view : narrowed(view, sectionsFor(filtered.project, view));
    const shown = shelf(shelfView, this.#facts?.value ?? null, {
      find: this.#find, show: this.#at.show ?? null,
      only: this.#at.only === "claude" ? "claude" : null, sort: this.#sort,
    });
    const label = this.#paneLabel();
    return html`<moxi-ui-frame back="Loadout" label=${label} @moxi-pane-close=${() => this.#open(NOTHING_OPEN)}>
      <div class="shelf-list">
        ${filtered !== null ? this.#filterLine(filtered, listed ?? [], view) : nothing}
        ${this.#shelfList(state, shown, placed, note, dir, ctx)}
        ${this.#jobsAt(null, ctx)}
        ${notes.map((line) => html`<p class="foot" data-line="foot" role="status">${line}</p>`)}
        ${this.#keys?.line ? html`<p class="keys">${this.#keys.line}</p>` : nothing}
      </div>
      <div slot="pane" class="pane">${this.#pane(ctx, dir)}</div>
    </moxi-ui-frame>`;
  }

  #shelfList(state: string, shown: ReturnType<typeof shelf>, placed: PlacedView | null,
             note: ReturnType<typeof noteGroup>, dir: SourceDir | null, ctx: Ctx) {
    const view = ctx.view;
    const canAct = !gateway() && !inWindow();
    const shownHarness = this.#at.show;
    const skills = view.items.filter((item) => item.scope === "user" && item.kind === "skill");
    const lensCount = shownHarness === undefined ? 0 : skills.filter((item) => {
      const harnesses = item.harnesses ?? view.harnesses;
      return harnesses.includes(shownHarness) && !item.disabled.includes("*") && !item.disabled.includes(shownHarness);
    }).length;
    const globalOpen = this.#at.piece === "global";
    const kept = this.#keptLines?.value?.kept ?? [];
    const empty = state === "empty" ? emptyLines(view) : null;
    return html`
      ${note !== null ? html`<section class="grp" data-group="note"><div class="gk">${note.label}</div><div class="gl">
        <div class="line"><span class="h" data-line="note-heading">${note.heading}</span><span class="r d sm">${note.aside}</span></div>
        <p class="d" data-line="note">${note.note}</p><p class="d" data-line="note-last">${note.last}</p>
      </div></section>` : nothing}
      ${state === "problem" ? html`<section class="needs"><div class="section-head"><h2>What needs you</h2></div>
        <p data-line="problem">${view.problem}</p></section>` : nothing}
      ${placed !== null ? html`<div class="needs">${this.#placed(placed, ctx)}</div>` : nothing}
      ${kept.map((copy) => html`<div class="kept-line" data-kept=${copy.copy}><span>Kept a copy of ${copy.target}
        <code>${copy.back}</code></span>${canAct ? html`<button class="act d" type="button"
          @click=${() => void this.#dismissKept(copy.copy)}>Dismiss</button>` : nothing}</div>`)}
      ${dir !== null && this.#filter === null ? this.#folder(view, dir, state === "empty") : nothing}
      <div class="tools" data-part="tools">
        <input class="find" type="search" placeholder="Find" aria-label="Find" .value=${this.#find}
          @input=${(event: Event) => { this.#find = (event.target as HTMLInputElement).value; this.requestUpdate(); }}>
        <select class="tool" aria-label="Show" .value=${this.#at.show ?? ""} @change=${(event: Event) => {
          const show = (event.target as HTMLSelectElement).value;
          const next = { ...this.#at };
          if (show === "") delete next.show;
          else next.show = show;
          this.#open(next);
        }}><option value="">Show: all</option>${view.shown.map((harness) => html`<option value=${harness}>Show: what ${
          harnessWord(harness)} gets</option>`)}</select>
        <button class="tool" type="button" aria-pressed=${this.#at.only === "claude" ? "true" : "false"}
          @click=${() => { const next = { ...this.#at }; if (next.only === "claude") delete next.only;
            else next.only = "claude"; this.#open(next); }}>Claude only ${shown.claude_only}</button>
        <select class="tool sort" aria-label="Sort" .value=${this.#sort} @change=${(event: Event) => {
          this.#sort = (event.target as HTMLSelectElement).value as ShelfSort; this.requestUpdate();
        }}><option value="az">A to Z</option><option value="changed">Recently changed</option></select>
        ${canAct ? html`<button class="tool add" type="button" @click=${(event: Event) => this.#openPane(
          { piece: "add", kind: null, name: null }, event.currentTarget as Element)}>Add…</button>` : nothing}
      </div>
      ${shownHarness !== undefined ? html`<p class="legend">${harnessWord(shownHarness)} gets ${lensCount} of your ${
        skills.length} skills. Dimmed items are not given to it.</p>` : nothing}
      ${state === "empty" && empty !== null ? html`<div class="empty-shelf"><p>${empty.line}</p><p>${empty.parts.map(
        (part) => part.code ? html`<code>${part.text}</code>` : part.text)}</p></div>` : nothing}
      ${state === "up" ? html`
        <section data-shelf-section="yours"><div class="section-head"><h2>Yours</h2><a href=${SETTINGS_ROUTE}>${
          SETTINGS_LINK}</a></div><div class="shelf-grid">
          <button type="button" class="shelf-row" data-shelf-row="global" aria-current=${globalOpen ? "true" : "false"}
            @click=${(event: Event) => this.#openPane({ piece: "global" }, event.currentTarget as Element)}>
            <span class="row-top"><span class="row-name">Global instructions</span></span>
            <span class="row-desc">${view.global.mode === "off" ? "Off" : `${view.global.files.length} harness forms`}</span>
          </button>
          ${shown.sections.find((section) => section.key === "yours")?.rows.map((row) => this.#shelfRow(row)) ?? nothing}
        </div></section>
        ${shown.sections.filter((section) => section.key !== "yours").map((section) => html`<section
          data-shelf-section=${section.key}><div class="section-head"><h2>${section.label}${section.sublabel !== null
            ? html`<span class="sub">${section.sublabel}</span>` : nothing}</h2></div>
          <div class="shelf-grid">${section.rows.map((row) => this.#shelfRow(row))}</div></section>`)}
        ${shown.rows.length === 0 ? html`<p class="empty-shelf">No items match.</p>` : nothing}
      ` : nothing}`;
  }

  #shelfRow(row: ShelfRow) {
    const address: Address = row.stray === null
      ? { piece: "item", section: row.scope, kind: row.kind, name: row.name }
      : { piece: "stray", harness: row.stray.harness, name: row.name };
    const open = this.#at.piece === address.piece && (address.piece === "item"
      ? this.#at.piece === "item" && this.#at.section === address.section && this.#at.kind === address.kind
        && this.#at.name === address.name
      : this.#at.piece === "stray" && this.#at.harness === address.harness && this.#at.name === address.name);
    return html`<button type="button" class="shelf-row ${row.dimmed ? "dimmed" : ""}" data-shelf-row=${row.key}
      aria-current=${open ? "true" : "false"} @click=${(event: Event) => this.#openPane(address,
        event.currentTarget as Element)}><span class="row-top"><span class="row-name">${row.name}${
        row.kind_word !== null ? html`<span class="row-kind">${row.kind_word}</span>` : nothing}</span></span>
      ${row.description !== null ? html`<span class="row-desc">${row.description}</span>` : nothing}
      <span class="row-meta">${row.note !== null ? html`<span>${row.note}</span>` : nothing}${
        row.uncommitted ? html`<span>Not committed yet</span>` : nothing}${row.changed_at !== null
          ? html`<span>${this.#changed(row.changed_at)}</span>` : nothing}</span></button>`;
  }

  #changed(at: string): string {
    try {
      return `changed ${times.date(at, { words: true })}`;
    } catch {
      return "changed";
    }
  }

  #paneLabel(): string {
    const at = this.#at;
    if (at.piece === "item" || at.piece === "stray") return at.name;
    if (at.piece === "global") return "Global instructions";
    if (at.piece === "add") return "Add to loadout";
    if (at.piece === "replace") return "Replace";
    return "Loadout";
  }

  #pane(ctx: Ctx, dir: SourceDir | null) {
    const at = this.#at;
    if (at.piece === "replace" && ctx.confirm !== null) {
      return this.#confirm(ctx.confirm, ctx, this.#openedPlace() ?? PLACED_PLACE,
        ctx.confirm.item ?? NOTHING_OPEN, { inItem: false });
    }
    if (at.piece === "add") {
      const picker = pickerOf(ctx.view, this.#projects?.value ?? null);
      if (at.kind === null) return html`${this.#paneHeader("Add to loadout")}${this.#addByName(picker, ctx)}`;
      const row = notListed(dir, ctx.view).find((one) => one.kind === at.kind && one.name === at.name);
      return row === undefined ? html`<p class="d">That file is no longer available.</p>`
        : html`${this.#paneHeader(`List ${row.name}`)}${this.#addOpen(row, picker, ctx)}`;
    }
    if (at.piece !== "item" && at.piece !== "global" && at.piece !== "stray") return nothing;
    const detailFeed = this.#detailOf(at);
    const detail = detailFeed?.value ?? null;
    if (detail === null) return html`${this.#paneHeader(this.#paneLabel())}<p class="d">${
      detailFeed?.failure?.why ?? READING}</p>`;
    return this.#detailPane(detail, ctx, at);
  }

  #paneHeader(title: string) {
    const canPop = this.#at.piece === "item" || this.#at.piece === "global" || this.#at.piece === "stray";
    return html`<div class="pane-head"><h2>${title}</h2><span class="pane-acts">${!inWindow() && canPop
      ? html`<button type="button" class="act" @click=${() => popOut("loadout", routeOf(this.#at))}>Pop out</button>
        ` : nothing}${!inWindow() ? html`<button type="button" class="act d"
          @click=${() => this.#frame()?.requestClose()}>Close</button>` : nothing}</span></div>`;
  }

  #detailPane(detail: ItemDetail, ctx: Ctx, at: Extract<Address, { piece: "item" | "global" | "stray" }>) {
    const canAct = !gateway() && !inWindow();
    const owner = at.piece === "item" ? (at.section === "user" ? "Yours" : `Held by ${at.section}`)
      : at.piece === "stray" ? `${harnessWord(at.harness)} folder` : "Yours";
    const selected = at.as ?? "source";
    const documents = [{ key: "source", label: at.piece === "global" ? "Combined" : "Source", text: detail.text },
      ...detail.forms.map((form) => ({ key: form.harness, label: harnessWord(form.harness), text: form.text })),
      ...detail.parts.map((part) => ({ key: part.harness, label: harnessWord(part.harness), text: part.text }))];
    const document = documents.find((one) => one.key === selected) ?? documents[0];
    const summary = [owner, detail.description_chars > 0 ? `${detail.description_chars.toLocaleString()} description characters` : null]
      .filter((part): part is string => part !== null).join(". ");
    return html`${this.#paneHeader(detail.name)}<p class="facts">${summary}.</p>
      ${detail.description !== null ? html`<h3>When agents load it</h3><p>${detail.description}</p>` : nothing}
      ${detail.forms.length > 0 ? html`<h3>Harnesses</h3>${detail.forms.map((form) => html`<div class="lane">
        <span class="harness">${harnessWord(form.harness)}</span><span class="lane-main"><b>${form.form ?? "not given"}</b>${
          form.state !== "ok" ? html` · ${form.state.replaceAll("-", " ")}` : nothing}${form.target !== null
            ? html`<span class="loss">${form.target}</span>` : nothing}${form.reason !== ""
              ? html`<span class="loss">${form.reason}</span>` : nothing}${form.losses.map((loss) => html`<span class="loss">Lost in conversion: ${loss}</span>`)}</span>
      </div>`)}` : nothing}
      ${canAct && at.piece === "item" && ctx.opened !== null ? this.#opened(ctx.opened,
        JSON.stringify([at.section, at.kind, at.name]), ctx) : nothing}
      ${canAct && at.piece === "global" ? this.#openedGlobal(openedGlobal(ctx.view), ctx) : nothing}
      ${canAct && at.piece === "stray" ? html`<p><button class="btn" type="button" @click=${() => void this.#moveIn(at)}>
        Move into your loadout…</button></p>` : nothing}
      ${documents.length > 1 ? html`<moxi-ui-tabs label="Read it as" @moxi-tab-select=${(event: CustomEvent<TabEvent>) => {
        if (event.detail.key !== null) this.#readAs(event.detail.key);
      }}>${documents.map((one) => html`<moxi-ui-tab key=${one.key} ?selected=${one.key === document.key}>${
        one.label}</moxi-ui-tab>`)}</moxi-ui-tabs>` : nothing}
      ${detail.files.length > 0 ? html`<h3>Files</h3><ul class="files">${detail.files.map((file) => html`<li>${
        file.path} · ${this.#bytes(file.size_bytes)}</li>`)}${detail.more_files > 0 ? html`<li>and ${detail.more_files} more</li>` : nothing}</ul>` : nothing}
      ${detail.commits.length > 0 ? html`<h3>Changes</h3><ul class="changes">${detail.commits.map((commit) => html`<li>${
        times.date(commit.at, { words: true })} · ${commit.subject}</li>`)}${detail.older_commits > 0
          ? html`<li>and ${detail.older_commits} older</li>` : nothing}</ul>` : nothing}
      <div class="reader"><moxi-ui-markdown show-contents .text=${document.text ?? ""}></moxi-ui-markdown></div>`;
  }

  #bytes(value: number): string {
    if (value < 1024) return `${value} B`;
    if (value < 1024 * 1024) return `${Math.round(value / 1024)} KB`;
    return `${(value / (1024 * 1024)).toFixed(1)} MB`;
  }

  async #dismissKept(copy: string): Promise<void> {
    await api("loadout", "api/kept-dismiss", { copy });
    void this.#keptLines?.refresh();
  }

  async #moveIn(at: Extract<Address, { piece: "stray" }>): Promise<void> {
    const stray = this.#facts?.value?.strays.find((one) => one.harness === at.harness && one.name === at.name);
    if (stray === undefined) return;
    await confirmRun({
      title: `Move ${at.name} into your loadout?`,
      lines: [`From ${stray.path}`, "It will be listed for every harness."], label: "Move in",
    }, async () => {
      await this.#act({ path: "api/take", body: { path: stray.path, job: freshJob() }, argv: ["take", stray.path] },
        itemPlace(JSON.stringify(["stray", at.harness, at.name])), NOTHING_OPEN);
      return true;
    });
  }

  // -- the filtered view -----------------------------------------------------------------

  /** `Project <key> ▾ · what sessions in <root> load`, the key a menu of every project, and
   * `All of loadout` at the right. */
  #filterLine(filtered: FilteredView, projects: Projects["projects"], view: View) {
    const choices = projectChoices(projects, filtered.project, view);
    return html`<div class="filt" data-part="filter" @keydown=${(event: KeyboardEvent) => {
      if (event.key !== "Escape" || !this.#menu) return;
      this.#menu = false;
      this.requestUpdate();
      void this.updateComplete.then(() => this.renderRoot.querySelector<HTMLElement>(".filt button.set")?.focus());
    }}>
      <span class="fl"><span class="k">${PROJECT_LABEL}</span><span class="anchor"><button type="button" class="set"
        data-action="project" aria-haspopup="menu" aria-expanded=${this.#menu ? "true" : "false"}
        @click=${() => { this.#menu = !this.#menu; this.requestUpdate(); }}>${filtered.key}<span class="v"
        aria-hidden="true">▾</span></button>${this.#menu ? html`<div class="menu" role="menu" aria-label=${PROJECT_LABEL}>
          ${choices.map((choice) => html`<button type="button" class="it" role="menuitemradio"
            aria-checked=${choice.picked ? "true" : "false"} data-project=${choice.key} @click=${() => {
              this.#menu = false;
              this.#filter = choice.key;
              this.#open({ piece: "project", key: choice.key });
              this.requestUpdate();
            }}><span aria-hidden="true">${choice.picked ? "✓" : nothing}</span><span>${choice.key}</span><span
            class="t">${choice.root}</span></button>`)}</div>` : nothing}</span><span class="sep">·</span><span
        data-line="filter-where">${filtered.where}</span></span>
      <a href="/m/loadout/" data-action="all" @click=${(event: MouseEvent) => {
        if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        this.#menu = false;
        this.#filter = null;
        this.#open(NOTHING_OPEN);
      }}>${ALL_OF_LOADOUT}</a>
    </div>`;
  }

  /** The project's own sections, `Yours too`, then the skills modules took over. The first
   * draws the harnesses' head row and the link to the project. */
  #filteredItems(filtered: FilteredView, ctx: Ctx) {
    const harnesses = ctx.view.harnesses;
    const own = filtered.own;
    const key = filtered.key;
    const link = html`<a class="pl" href=${`/m/projects/open/${encodeURIComponent(key)}`} data-action="project-page"
      @click=${(event: MouseEvent) => {
        if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        navigate("projects", `open/${encodeURIComponent(key)}`);
      }}>${PROJECT_LINK}</a>`;
    return html`
      ${own.map((one, at) => this.#group(one.group, harnesses, ctx,
                                          { head: at === 0, label: one.label, count: one.count, ...(at === 0 ? { link } : {}) }))}
      ${this.#group(filtered.yours.group, harnesses, ctx,
                    { head: own.length === 0, label: filtered.yours.label, count: filtered.yours.count })}
      ${filtered.modules.map((group) => this.#group(group, harnesses, ctx, { head: false }))}`;
  }

  // -- the line under an act -------------------------------------------------------------

  /** The line under the act the page put at `place`, if any. */
  #jobsAt(place: string | null, ctx: Ctx) {
    const sent = ctx.places.get(place);
    return sent === undefined ? nothing : this.#jobBlock(sent, ctx.view);
  }

  #jobBlock(sent: Sent, view: View) {
    const ended = sent !== this.#running;
    if (sent.said !== null) {
      return html`<div class="job" data-part="job" data-place=${sent.place ?? ""}><p data-line="job">${
        `${sent.command}: ${sent.said}`}</p></div>`;
    }
    const line = followLine(sent.job, sent.command, view, sent.stopped);
    const job = sent.job;
    const kept = ended && job !== null ? keptLines(job.outcome?.kept ?? [], view.home) : [];
    const show = ended && this.#showing && job !== null ? showView(job, view) : null;
    return html`<div class="job" data-part="job" data-place=${sent.place ?? ""}>
      <div class="line"><span data-line="job">${line.line}</span>${ended && line.hasMore
        ? html`<button type="button" class="act d" data-action="show" aria-expanded=${this.#showing ? "true" : "false"}
            @click=${() => { this.#showing = !this.#showing; this.requestUpdate(); }}>${this.#showing ? "Hide" : "Show"}</button>`
        : nothing}</div>
      ${show !== null ? html`<div class="more" data-part="show">
        ${show.problems.map((p) => html`<div class="p"><div class="line"><span>${p.sentence}</span><span class="w">${p.word}</span></div>
          <p>${p.where}</p><p>${p.fix}</p></div>`)}
        ${show.lines.map((text) => html`<p data-line="show-line">${text}</p>`)}</div>` : nothing}
      ${kept.map((k, at) => html`<div class="kept" data-part="kept">
        <div class="line"><span class="t" data-line="kept">${k.text}</span>${this.#copyButton(`kept:${at}`, k.copy)}</div>
        <div class="line back"><span data-line="back">${k.before !== null ? `${k.before} ` : ""}<code>${k.back}</code> ${k.after}</span>${
          this.#copyButton(`back:${at}`, k.back)}</div></div>`)}
    </div>`;
  }

  // -- Placed --------------------------------------------------------------------------------

  /** A problem's act: its button, or with the note set nothing here (the command shows
   * under the fix). Replace opens its confirm under the problem. */
  #actButton(act: ProblemAct | null, typed: boolean, place: string, ctx: Ctx,
             { quiet = false } = {}) {
    if (act === null || typed) return nothing;
    if (act.verb === "replace") {
      return html`<button type="button" class="act" data-action="replace"
        @click=${() => void this.#replaceDialog(act.section ?? "user", act.id ?? "", ctx, place)}>Replace</button>`;
    }
    return html`<button type="button" class="act ${quiet ? "d" : ""}" data-action="install" ?disabled=${this.#busy}
      @click=${() => void this.#act(installAct(act.scope), place)}>${act === INSTALL_ALL ? "Install all" : "Install"}</button>`;
  }

  #command(act: ProblemAct | null, key: string) {
    if (act === null) return nothing;
    const command = actCommand(act);
    return html`<div class="cmd"><code data-line="command">${command}</code>${this.#copyButton(key, command)}</div>`;
  }

  #placed(placed: PlacedView, ctx: Ctx) {
    const typed = ctx.typed;
    const fine = placed.problems.length === 0;
    const allAtVerdict = !fine && placed.installAll === "verdict";
    return html`<section class="grp" data-group="placed"><div class="gk">What needs you</div><div class="gl">
      <div class="line"><span class=${placed.heavy ? "h" : ""} data-line="verdict">${placed.verdict}</span>${fine
        ? html`<span class="r d" data-line="counts">${placed.counts}</span>`
        : allAtVerdict ? this.#actButton(INSTALL_ALL, typed, INSTALL_ALL_PLACE, ctx) : nothing}</div>
      ${allAtVerdict && typed ? this.#command(INSTALL_ALL, "install-all") : nothing}
      ${allAtVerdict ? this.#jobsAt(INSTALL_ALL_PLACE, ctx) : nothing}
      ${repeat(placed.problems, (problem) => problem.key, (problem) => this.#problem(problem, ctx))}
      ${fine ? nothing : html`<div class="line counts sm"><span class="d" data-line="counts">${placed.counts}</span>${
        allAtVerdict ? nothing : this.#actButton(INSTALL_ALL, typed, INSTALL_ALL_PLACE, ctx, { quiet: true })}</div>
        ${!allAtVerdict && typed ? this.#command(INSTALL_ALL, "install-all") : nothing}
        ${allAtVerdict ? nothing : this.#jobsAt(INSTALL_ALL_PLACE, ctx)}`}
      ${this.#jobsAt(PLACED_PLACE, ctx)}
    </div></section>`;
  }

  #problem(problem: Problem, ctx: Ctx) {
    const typed = ctx.typed;
    const place = problemPlace(problem.key);
    return html`<div class="prob" data-problem=${problem.key} data-word=${problem.word}>
      <div class="line l1"><span data-line="sentence">${problem.sentence}</span><b class="r" data-line="word">${problem.word}</b></div>
      <p class="d sm" data-line="where">${problem.where}</p>
      <div class="line sm"><span class="d" data-line="fix">${fixLine(problem, { typed })}${problem.fixNote !== null
        ? html` <span class="d" data-line="fix-note">${problem.fixNote}</span>` : nothing}</span>${
        problem.copy !== null ? this.#copyButton(`copy:${problem.key}`, problem.copy)
          : this.#actButton(problem.act, typed, place, ctx)}</div>
      ${typed ? this.#command(problem.act, problem.key) : nothing}
      ${ctx.confirm !== null && ctx.confirm.problem === problem.key ? this.#confirm(ctx.confirm, ctx, place, NOTHING_OPEN) : nothing}
      ${this.#jobsAt(place, ctx)}
    </div>`;
  }

  // -- Folder ----------------------------------------------------------------------------------

  #folder(view: View, dir: SourceDir | null, empty: boolean) {
    const folder = folderView(view, dir, { empty });
    if (folder === null) return nothing;
    return html`<section class="grp" data-group="folder"><div class="gk">Folder</div><div class="gl">
      <div class="line"><span><span data-line="folder">${folder.path}</span>${folder.line !== null
        ? html`<span class="d" data-line="uncommitted">  ${folder.line}</span>` : nothing}</span>
        <a class="r d sm" href=${`/m/ui/${SETTINGS_ROUTE}`} data-action="settings"
           @click=${(event: MouseEvent) => {
             if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
             event.preventDefault();
             navigate("ui", SETTINGS_ROUTE);
           }}>${SETTINGS_LINK}</a></div>
      ${folder.names !== null ? html`<p class="d sm" data-line="names">${folder.names}</p>` : nothing}
    </div></section>`;
  }

  // -- the items -------------------------------------------------------------------------------

  #items(ctx: Ctx) {
    const items = itemsView(ctx.view);
    return repeat(items.groups, (group) => group.key, (group, at) => this.#group(group, items.harnesses, ctx,
                                                                             { head: at === 0 }));
  }

  #group(group: GroupView, harnesses: readonly string[], ctx: Ctx,
         { head, label = group.label, count = group.count, link = nothing }: GroupLabel) {
    const scope = scopeOf(group.section);
    const openKindHere = group.kinds === null ? null : openKind(ctx.openAt ?? this.#at, scope);
    return html`<section class="grp" data-group=${group.key}><div class="gk"><span data-line="label">${label}</span>
      <span class="n" data-line="count">${count}</span>${link}</div><div class="gl">
      ${group.empty !== null ? html`<p class="d" data-line="empty">${group.empty}</p>` : html`<div class="grid"
        style=${`--h: ${harnesses.length}`}>
        ${head ? html`<div class="ir hd"><span class="nm"></span>${harnesses.map((harness) => html`<span class="c"
          data-harness=${harness}>${harnessWord(harness)}</span>`)}<span class="o"></span></div>` : nothing}
        ${group.kinds !== null
          ? group.kinds.map((kind) => this.#kind(kind, scope, kind.kind === openKindHere, ctx))
          : group.rows.map((row) => this.#item(row, ctx, { folded: false }))}
        ${group.global !== null ? this.#global(group.global, ctx) : nothing}
      </div>`}</div></section>`;
  }

  #cell(cell: CellView) {
    return html`<span class="c ${TONES[cell.tone]}" data-harness=${cell.harness} data-word=${cell.word ?? ""}>${cell.word ?? ""}</span>`;
  }

  /** `Open`, or `Close` on what is open. */
  #openButton(open: boolean, address: Address, back: Address, what: string) {
    return html`<button type="button" class="o" data-action=${open ? "close" : "open"} aria-expanded=${open ? "true" : "false"}
      aria-label=${`${open ? "Close" : "Open"} ${what}`}
      @click=${() => this.#open(open ? back : address)}>${open ? "Close" : "Open"}</button>`;
  }

  #item(row: ItemRow, ctx: Ctx, { folded }: { folded: boolean }) {
    const scope = row.item.scope;
    const open = ctx.openAt !== null && opensItem(ctx.openAt, scope, row.kind, row.name) && ctx.opened !== null;
    return html`<div class="ir" data-item=${row.key}><span class="nm">${row.name}<span class="k d">${
      folded ? "" : row.kindWord}</span></span>
      ${row.cells.map((cell) => this.#cell(cell))}${this.#openButton(open, itemAddress(scope, row.kind, row.name),
                                                                     closed(this.#at, folded), row.name)}</div>
      ${row.second !== null ? html`<p class="two d" data-line="second">${row.second}</p>` : nothing}
      ${open ? this.#opened(ctx.opened!, row.key, ctx) : nothing}`;
  }

  #kind(kind: KindRow, scope: string, open: boolean, ctx: Ctx) {
    return html`<div class="ir" data-kind=${kind.kind}><span class="nm">${kindFolded(kind.kind)}<span class="k d">${
      kind.rows.length}</span></span>
      ${kind.cells.map((cell) => html`<span class="c k ${TONES[cell.tone]}" data-harness=${cell.harness}>${cell.text ?? ""}</span>`)}${
        this.#openButton(open, { piece: "kind", section: scope, kind: kind.kind }, NOTHING_OPEN, kind.label)}</div>
      ${open ? html`<div class="kopen" data-part="kind">${kind.rows.map((row) => this.#item(row, ctx, { folded: true }))}</div>`
        : nothing}`;
  }

  #global(row: GlobalRow, ctx: Ctx) {
    const open = this.#at.piece === "global";
    return html`<div class="ir" data-item="global"><span class="nm">${row.label}<span class="k d" data-line="mode">${
      row.mode}</span></span>
      ${row.cells.map((cell) => this.#cell(cell))}${this.#openButton(open, { piece: "global" }, NOTHING_OPEN, row.label)}</div>
      ${open ? this.#openedGlobal(openedGlobal(ctx.view), ctx) : nothing}`;
  }

  // -- the opened item -------------------------------------------------------------------------

  #opened(opened: OpenedItem, key: string, ctx: Ctx) {
    const from = fromParts(opened.from);
    const place = itemPlace(key);
    const typed = ctx.typed;
    return html`<div class="det" data-part="opened" data-item=${key}>
      <div class="r"><span class="k">From</span><span class="f" data-line="from">${from.lead}${from.rest !== null
        ? html` <span class="d">· ${from.rest}</span>` : nothing}</span><span></span></div>
      ${opened.lines.map((line) => html`${this.#harnessLine(line, typed, opened, ctx)}${ctx.confirm !== null
        && ctx.confirm.item !== null && line.replace?.id === ctx.confirm.id ? this.#confirm(ctx.confirm, ctx, place,
                                                                                          ctx.confirm.item, { inItem: true })
        : nothing}`)}
      ${ctx.confirm !== null && ctx.confirm.item !== null && !opened.lines.some((line) => line.replace?.id === ctx.confirm!.id)
        ? this.#confirm(ctx.confirm, ctx, place, ctx.confirm.item, { inItem: true }) : nothing}
      ${opened.enableAll !== null ? html`<div class="foot">${typed ? nothing
        : html`<button type="button" class="act" data-action="enable-all" ?disabled=${this.#busy}
            @click=${() => void this.#act(opened.enableAll!.act, place)}>${opened.enableAll.label}</button>`}
        ${opened.enableAll.note !== "" ? html`<span class="d" data-line="enable-all">${opened.enableAll.note}</span>` : nothing}
        ${typed ? this.#typed(opened.enableAll.act.argv, `${key}:enable-all`) : nothing}</div>` : nothing}
      <div class="foot">${typed ? html`<span class="d">${opened.remove.label}</span>`
        : html`<button type="button" class="act d" data-action="remove" ?disabled=${this.#busy}
            @click=${() => void this.#removeDialog(opened, place)}>${opened.remove.label}</button>`}
        <span class="d" data-line="remove">${opened.remove.note}</span>
        ${typed ? this.#typed(opened.remove.act.argv, `${key}:remove`) : nothing}</div>
      ${this.#jobsAt(place, ctx)}
    </div>`;
  }

  #harnessLine(line: HarnessLine, typed: boolean, opened: OpenedItem, ctx: Ctx) {
    const heavy = line.word !== null && line.word !== "placed" && line.word !== "off";
    const sub = [line.why, ...line.notes].filter((text): text is string => text !== null && text !== "");
    // A line that can be replaced offers Replace, which opens its confirm under the line;
    // else its toggle.
    const replace = line.replace;
    const toggle = replace === null ? line.toggle : null;
    const argv = line.replace !== null ? replaceArgv(line.replace) : toggle?.act.argv ?? null;
    return html`<div class="r" data-harness=${line.harness}><span class="k">${line.label}</span><span class="f">${
      line.word !== null ? html`<span class=${heavy ? "h" : ""} data-line="word">${line.word}</span>` : nothing}${
      line.where !== null ? html` <span class="d" data-line="where">· ${line.where}</span>` : nothing}${
      sub.length > 0 ? html`<span class="sub" data-line="why">${sub.join(" ")}</span>` : nothing}${
      typed && argv !== null ? this.#typed(argv, `${line.harness}:act`) : nothing}</span>${
      replace !== null && !typed ? html`<button type="button" class="x act" data-action="replace"
        @click=${() => void this.#replaceDialog(replace.section, replace.id, ctx, this.#openedPlace())}>Replace</button>`
      : toggle !== null && !typed ? html`<button type="button" class="x" data-action=${toggle.label === "Turn on" ? "turn-on" : "turn-off"}
        ?disabled=${this.#busy} @click=${() => void this.#act(toggle.act, this.#openedPlace())}>${toggle.label}</button>`
        : html`<span></span>`}</div>`;
  }

  /** The place of the item open now. */
  #openedPlace(): string | null {
    const at = this.#at;
    return at.piece === "item" ? itemPlace(JSON.stringify([at.section, at.kind, at.name])) : null;
  }

  async #replaceDialog(section: string, id: string, ctx: Ctx, place: string | null): Promise<void> {
    const rows = replaceRows(ctx.view, problemsOf(ctx.view), section, id);
    if (rows.length === 0) return;
    const path = `api/replace-preview?id=${encodeURIComponent(id)}&section=${encodeURIComponent(section)}`;
    const answer = await api("loadout", path);
    const preview = answer.status === 200 ? parseReplacePreview(answer.data) : null;
    const shown = confirmView(rows, preview, ctx.view);
    if (!shown.canReplace || shown.scope === null) {
      toast(preview?.problem ?? "That item can't be replaced now.");
      return;
    }
    const lines: SheetLine[] = [];
    if (shown.what !== null) lines.push(shown.what);
    lines.push(...shown.notes);
    if (shown.target !== null) lines.push([shown.target, shown.legend].filter(Boolean).join(" · "));
    for (const line of shown.diff) {
      const mark = line.startsWith("+") && !line.startsWith("+++") ? "added"
        : line.startsWith("-") && !line.startsWith("---") ? "removed" : "same";
      lines.push({ text: line, mark });
    }
    if (shown.showAll !== null) lines.push(shown.showAll);
    if (shown.stays !== null) lines.push(shown.stays);
    await confirmRun({ title: shown.question, lines, label: "Replace" }, async () => {
      await this.#act(replaceAct(id, shown.scope!, freshJob()), place);
      return true;
    });
  }

  async #removeDialog(opened: OpenedItem, place: string): Promise<void> {
    await confirmRun({ title: `${opened.remove.label}?`, lines: [opened.remove.note], label: "Remove" }, async () => {
      await this.#act(opened.remove.act, place, NOTHING_OPEN);
      return true;
    });
  }

  // -- Replace's confirm ------------------------------------------------------------------------

  /** Where the confirm for `id` in `section` goes, or null when nothing there can be
   * replaced now. */
  #confirmAt(view: View, problems: readonly Problem[], section: string, id: string): ConfirmAt | null {
    const rows = replaceRows(view, problems, section, id);
    if (rows.length === 0) return null;
    if (this.#replaceItem === null) {
      const problem = problems.find((p) => p.act?.verb === "replace" && p.act.id === id && p.act.section === section);
      if (problem !== undefined) return { section, id, rows, problem: problem.key, item: null };
    }
    const named = /^([a-z]+):([^@]+)@/.exec(id);
    const item = this.#replaceItem ?? (named === null ? null : itemAddress(section, named[1], named[2]));
    return { section, id, rows, problem: null, item };
  }

  /** The confirm in place: the question, what moves or is kept and where, the lines whose
   * fact is set, the target with the diff's legend, the diff, what stays, and `Replace`
   * and `Cancel`. `back` is what Cancel and the job's end open. */
  #confirm(at: ConfirmAt, ctx: Ctx, place: string, back: Address, { inItem = false } = {}) {
    const feed = this.#previewOf(at.section, at.id);
    const conf = confirmView(at.rows, feed.value, ctx.view);
    const said = feed.value?.problem ?? (feed.value === null ? feed.failure?.why ?? null : null);
    const head = (text: string): [string, string] => {
      const cut = text.indexOf(" ");
      return cut < 0 ? [text, ""] : [text.slice(0, cut), text.slice(cut + 1)];
    };
    const scope = conf.scope;
    const diff = [...conf.diff, ...(this.#wholeDiff ? conf.more : [])];
    const legend = [conf.target, conf.legend].filter((part) => part !== null && part !== "").join(" · ");
    return html`<div class="cf ${inItem ? "in" : ""}" data-part="confirm" role="group" aria-label="Replace">
      <p class="q" data-line="question">${conf.question}</p>
      ${feed.value === null && feed.failure === null ? html`<p class="d sm" data-line="reading">${READING}</p>` : nothing}
      ${said !== null ? html`<p class="d sm" data-line="preview-problem">${said}</p>` : nothing}
      ${conf.what !== null ? html`<div class="cr"><span class="k">${head(conf.what)[0]}</span><span data-line="what">${
        head(conf.what)[1]}</span></div>` : nothing}
      ${conf.notes.map((note) => html`<div class="cr"><span class="k"></span><span class="d" data-line="note">${note}</span></div>`)}
      ${conf.what !== null ? html`<div class="cr"><span class="k"></span><span><span class="cap d" data-line="legend">${legend}</span>${
        diff.length > 0 ? html`<pre data-line="diff">${diff.join("\n")}</pre>` : nothing}${
        conf.showAll !== null && !this.#wholeDiff ? html`<button type="button" class="act d" data-action="show-all"
          @click=${() => { this.#wholeDiff = true; this.requestUpdate(); }}>${conf.showAll}</button>` : nothing}</span></div>` : nothing}
      ${conf.stays !== null ? html`<div class="cr"><span class="k">${head(conf.stays)[0]}</span><span data-line="stays">${
        head(conf.stays)[1]}</span></div>` : nothing}
      ${ctx.typed && scope !== null && conf.canReplace ? this.#typed(replaceAct(at.id, scope, "").argv, "confirm-replace") : nothing}
      <div class="btns">${ctx.typed ? nothing : html`<button type="button" class="btn" data-action="confirm-replace"
          ?disabled=${!conf.canReplace || scope === null || this.#busy}
          @click=${() => { if (scope !== null) void this.#act(replaceAct(at.id, scope, freshJob()), place, back); }}>Replace</button>`}
        <button type="button" class="lnk" data-action="cancel" @click=${() => this.#open(back)}>Cancel</button></div>
    </div>`;
  }

  // -- Not listed and Add ------------------------------------------------------------------------

  /** Not listed: each file no section lists, with Add, and Add by name, which is always
   * there: it lists what no file in the folder shows (a hook, a permission rule, an MCP
   * server, or an item another section lists). Its line sits under an opened Add, else
   * at the group's foot. */
  #notListed(ctx: Ctx, dir: SourceDir | null) {
    const rows = notListed(dir, ctx.view);
    const at = this.#at;
    const byName = at.piece === "add" && at.kind === null;
    const addOpen = at.piece === "add" && rows.some((row) => at.kind === row.kind && at.name === row.name);
    const picker = pickerOf(ctx.view, this.#projects?.value ?? null);
    return html`<section class="grp" data-group="unlisted"><div class="gk">Not listed</div><div class="gl">
      ${rows.map((row) => {
        const open = at.piece === "add" && at.kind === row.kind && at.name === row.name;
        return html`<div class="ir" data-unlisted=${row.key}><span class="nm">${row.name}<span class="k d">${row.line}</span></span>
          <button type="button" class="o add" data-action=${open ? "close" : "add"} aria-expanded=${open ? "true" : "false"}
            @click=${() => this.#open(open ? NOTHING_OPEN : { piece: "add", kind: row.kind, name: row.name })}>${
            open ? "Close" : "Add"}</button></div>
          ${open ? this.#addOpen(row, picker, ctx) : nothing}`;
      })}
      ${byName ? this.#addByName(picker, ctx) : addOpen ? nothing : html`<div class="line byname">${this.#byNameButton()}</div>`}
    </div></section>`;
  }

  #picker(picker: Picker) {
    return html`<select class="pick" data-line="add-to" aria-label="Add to" @change=${(event: Event) => {
      this.#addTo = (event.target as HTMLSelectElement).value;
      this.requestUpdate();
    }}>${picker.options.map((option) => html`<option value=${option.value} ?selected=${option.value === this.#addTo}>${
      option.label}</option>`)}</select>${picker.line !== null
      ? html`<span class="sub" data-line="picker">${picker.line}</span>` : nothing}`;
  }

  /** `For every harness ▾`: every harness, or one harness on this machine. */
  #harnessPicker(options: HarnessOption[]) {
    return html`<select class="pick" data-line="add-for" aria-label="For" @change=${(event: Event) => {
      this.#addFor = (event.target as HTMLSelectElement).value;
      this.requestUpdate();
    }}>${options.map((option) => html`<option value=${option.value} ?selected=${option.value === this.#addFor}>${
      option.label}</option>`)}</select>`;
  }

  /** The harness Add names: `For`'s choice, every harness (null) when it is gone. */
  #addHarness(options: HarnessOption[]): string | null {
    return options.find((option) => option.value === this.#addFor)?.harness ?? null;
  }

  /** The section Add names: the picker's choice, Your items when it is gone. */
  #addSection(picker: Picker): string | null {
    return picker.options.find((option) => option.value === this.#addTo)?.section ?? null;
  }

  #addButtons(act: PageAct | null, ctx: Ctx) {
    return html`<div class="cf in plain">
      ${ctx.typed && act !== null ? this.#typed(act.argv, "add") : nothing}
      <div class="btns">${ctx.typed ? nothing : html`<button type="button" class="btn" data-action="confirm-add"
          ?disabled=${act === null || this.#busy}
          @click=${() => { if (act !== null) void this.#act(act, ADD_PLACE, NOTHING_OPEN); }}>Add and place</button>`}
        <button type="button" class="lnk" data-action="cancel" @click=${() => this.#open(NOTHING_OPEN)}>Cancel</button></div>
      <p class="d sm" data-line="add-note">${ADD_NOTE}</p>
      ${this.#jobsAt(ADD_PLACE, ctx)}</div>`;
  }

  #addOpen(row: NotListedRow, picker: Picker, ctx: Ctx) {
    const harnesses = harnessPicker(ctx.view);
    const act = addAct(row.kind, row.name, this.#addSection(picker), this.#addHarness(harnesses));
    return html`<div class="det" data-part="add">
      <div class="r"><span class="k">Add to</span><span class="f">${this.#picker(picker)}</span><span></span></div>
      <div class="r"><span class="k">For</span><span class="f">${this.#harnessPicker(harnesses)}</span><span></span></div>
      <div class="r"><span class="k">From</span><span class="f" data-line="from">${row.from.replace(/^From /, "")}</span><span></span></div>
      ${this.#addButtons(act, ctx)}
      <div class="foot">${this.#byNameButton()}</div>
    </div>`;
  }

  #byNameButton() {
    return html`<button type="button" class="act d" data-action="by-name"
      @click=${() => this.#open({ piece: "add", kind: null, name: null })}>${BY_NAME}</button>`;
  }

  #addByName(picker: Picker, ctx: Ctx) {
    const name = this.#addName.trim();
    const harnesses = harnessPicker(ctx.view);
    const act = name === "" ? null : addAct(this.#addKind, name, this.#addSection(picker), this.#addHarness(harnesses));
    return html`<div class="det" data-part="add">
      <div class="r"><span class="k">Kind</span><span class="f"><select class="pick" data-line="kind" aria-label="Kind"
        @change=${(event: Event) => { this.#addKind = (event.target as HTMLSelectElement).value; this.requestUpdate(); }}>${
        ADD_KINDS.map((kind) => html`<option value=${kind} ?selected=${kind === this.#addKind}>${kindWord(kind)}</option>`)}</select></span><span></span></div>
      <div class="r"><span class="k">Name</span><span class="f"><input class="pick" data-line="name" aria-label="Name"
        .value=${this.#addName} @input=${(event: Event) => {
          this.#addName = (event.target as HTMLInputElement).value;
          this.requestUpdate();
        }}></span><span></span></div>
      <div class="r"><span class="k">Add to</span><span class="f">${this.#picker(picker)}</span><span></span></div>
      <div class="r"><span class="k">For</span><span class="f">${this.#harnessPicker(harnesses)}</span><span></span></div>
      ${this.#addButtons(act, ctx)}
    </div>`;
  }

  // -- the opened global file ------------------------------------------------------------------

  #openedGlobal(global: OpenedGlobal, ctx: Ctx) {
    const typed = ctx.typed;
    const off = (): void => { void this.#globalOffDialog(global); };
    return html`<div class="det" data-part="opened" data-item="global">
      ${global.from !== null ? html`<div class="r"><span class="k">From</span><span class="f" data-line="from">${
        global.from.replace(/^From /, "")}</span><span></span></div>` : nothing}
      <div class="r"><span class="k">Mode</span><span class="f"><span class="tri" role="group" aria-label="Mode">${
        global.modes.map((mode) => mode.current
          ? html`<span class="s" data-mode=${mode.mode} aria-current="true">${mode.label}</span>`
          : typed ? html`<span data-mode=${mode.mode}>${mode.label}</span>`
          : html`<button type="button" data-mode=${mode.mode} ?disabled=${this.#busy}
              @click=${() => (mode.act === null ? off() : void this.#act(mode.act, GLOBAL_PLACE))}>${mode.label}</button>`)}
      </span>${typed ? global.modes.filter((mode) => !mode.current).map((mode) => this.#typed(
        mode.act === null ? globalOffAct("").argv : mode.act.argv, `mode:${mode.mode}`)) : nothing}</span><span></span></div>
      <div class="r"><span class="k"></span><span class="f d" data-line="mode-line">${global.line}</span><span></span></div>
      ${global.files.map((file) => {
        const shown = this.#diffs.has(file.harness);
        return html`<div class="r" data-harness=${file.harness}><span class="k">${file.label}</span><span class="f"><span
          data-line="file">${file.file}</span> <span class="d">${[file.adds, file.next].filter((t) => t !== null)
            .map((t) => `· ${t}`).join(" ")}</span>${shown && file.diff !== null
            ? html`<pre data-line="diff">${file.diff}</pre>` : nothing}</span>${file.diff !== null
          ? html`<button type="button" class="x" data-action="diff" aria-expanded=${shown ? "true" : "false"} @click=${() => {
              const next = new Set(this.#diffs);
              if (shown) next.delete(file.harness);
              else next.add(file.harness);
              this.#diffs = next;
              this.requestUpdate();
            }}>${shown ? "Hide" : "Show"}</button>` : html`<span></span>`}</div>`;
      })}
      ${global.turnOff !== null ? html`<div class="foot">${typed ? html`<span class="d">${global.turnOff.label}</span>`
        : html`<button type="button" class="act d" data-action="global-off" ?disabled=${this.#busy}
            @click=${off}>${global.turnOff.label}</button>`}
        <span class="d" data-line="turn-off">${global.turnOff.note}</span>
        ${typed ? this.#typed(globalOffAct("").argv, "global-off") : nothing}</div>` : nothing}
      ${this.#jobsAt(GLOBAL_PLACE, ctx)}
    </div>`;
  }

  async #globalOffDialog(global: OpenedGlobal): Promise<void> {
    if (global.turnOff === null) return;
    await confirmRun({ title: global.turnOff.confirm, lines: [global.turnOff.note], label: "Turn off" }, async () => {
      await this.#act(globalOffAct(freshJob()), GLOBAL_PLACE);
      return true;
    });
  }

  #emptyGlobal(view: View) {
    const global = emptyGlobal(view);
    return html`<section class="grp" data-group="global"><div class="gk">Global file</div><div class="gl">
      <p><span data-line="mode">${global.mode}</span>${global.line !== null
        ? html`<span class="d" data-line="mode-line">  ${global.line}</span>` : nothing}</p></div></section>`;
  }
}

/** Where Replace's confirm is drawn: under its problem (`problem` its key), or in the opened
 * item `item` under the harness line whose Replace names `id`. */
interface ConfirmAt {
  section: string;
  id: string;
  rows: ViewRow[];
  problem: string | null;
  item: Address | null;
}

/** How a group is labelled: drawn with the harnesses' head row or not, and in the filtered
 * view under its own label and count, with a link under them. */
interface GroupLabel {
  head: boolean;
  label?: string;
  count?: string;
  link?: unknown;
}

/** What one drawing of the page shares between its parts. */
interface Ctx {
  view: View;
  /** The note is set: every act shows as its command. */
  typed: boolean;
  /** The item open now, or null. */
  opened: OpenedItem | null;
  /** The item's address, open by its own address or around Replace's confirm. */
  openAt: Address | null;
  /** Replace's confirm, when one is open. */
  confirm: ConfirmAt | null;
  /** The line under an act, by the place it goes (null: the foot). */
  places: Map<string | null, Sent>;
}

if (!customElements.get(TAG)) customElements.define(TAG, LoadoutPage);
