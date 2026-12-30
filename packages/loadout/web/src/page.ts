// <moxi-loadout-page route="...">: loadout's panel, a shelf of every item in the kit's
// list-and-pane frame (`<moxi-ui-frame>`), drawn with the kit's `kitStyles`. The list side
// is the kit's page (`.moxi-page`); from top to bottom:
//
// - The header: `Loadout`, the summary (how many items, how many placements need the user,
//   how many items are for Claude Code alone, each number in the text's colour), and at the
//   right `Add…` (at the desk) and `Settings › loadout`, a quiet link. While narrowed to a
//   project, its line (the project, its menu, `All of loadout`) stands under the header.
// - `This page`, one plain box, only while the harness homes' note is set: the page's acts
//   are off, and each act shows as the command the user would type, with `Copy`.
// - A manifest that can't be read: one failure notice with its words.
// - The needs box: the `yours` mark and the line counting the placements that need the user
//   at weight 600 (the done mark and the verdict with none), each problem in three lines
//   (what, where, the fix and its act), split by hairlines, then `The other N are placed as
//   you chose`, with Install all on the first line or the last.
// - The kept lines, one box: each copy a page job kept, `Your edit to <target> is kept at
//   <copy>`, the way back as a command with `Copy`, and Dismiss. No act clears them.
// - Folder, a section with its box: the loadout folder, its files git hasn't committed, and
//   each skill or agent file in it that no section lists, with `List it…`.
// - The toolbar: Find, Show (the lens of one harness), Unused (with usage, while its count
//   can say so) and Claude only (buttons with `aria-pressed`), and the sort; it wraps. Under
//   it the lens's legend and, while the shelf holds only them, the unused skills' line.
// - The shelf, a section each with its heading, its count and one box with one table (the
//   kit's rows, `layout="table"`): Yours (the global instructions first), From modules (a
//   heading row per module), Held by projects (a heading row per project), and Loaded, but
//   not in your loadout (the strays). Columns: Item, Kind, What it does (the description's
//   first sentence, whole), Note (where a harness doesn't get it, and `Not committed yet`),
//   Changed and, with usage, Loads (a skill's loads over the last 30 days). A box under
//   960 px drops Changed first, then Kind, then What it does; with the pane open the list
//   keeps Item, Loads and the chevron, the kind and note on a dim second line. At 720 px and
//   under a row is a stacked card. With usage, what the counts cover and what they did not
//   read stand under the tables, since that answer comes after the rows are drawn and must
//   not move them; the skills loaded from outside the loadout come last, a plain list in a
//   box.
// - The dim foot lines: the view's notes, why a read failed, and the line for an address
//   whose item is gone; then the keys' line.
//
// A row's chevron (`Open <name>`) or its line opens the item in the pane beside the shelf;
// the row then stands open on the selected tint, its chevron says `Close <name>` and closes
// the pane, and the row's own opened part is one dim line (what it does, when it changed).
// The rows take the focus the list keys move (j and k, Enter opens, Escape closes), and the
// focus goes back to the row once the pane closes. The pane: the facts line, when agents
// load it, with usage a skill's use over the last 30 days, a lane per harness with its act
// and any kept line for that harness, Remove, Read it as (the kit's tabs), Files, Changes
// and the document. A hook, permission rule or MCP server shows what it writes where the
// document would go. Add opens in the pane too: the folder's unlisted files first, then Add
// by name. Replace, Remove, Move in and Turn off the global instructions confirm in the
// kit's sheet. In the kit's window form (`o`, Pop out) the pane stands alone and reads
// only, and an agent's or the global instructions' forms stand side by side.
//
// At `project/<key>` the shelf is narrowed to what sessions in that project load, under a
// line naming the project (a menu of every project) with `All of loadout` at its right.
// The page writes what is open into its address with `history.replaceState`.
//
// It places what the models (`placed-model.ts`, `shelf-model.ts`, `opened-model.ts`,
// `job-model.ts`, `frame-model.ts`) return; every word comes from there. Colour from the
// kit's tokens alone: a problem rises by its order, its mark and weight 600.
//
// States: `Reading…` while the first read waits; a failed read is the title and one
// failure notice; an empty loadout is the kit's empty state, `Nothing is listed yet`, with
// the sentence naming the manifest under it; `No items match.` when the filters leave no
// row.
//
// It reads `/api/view`, `/api/folder`, `/api/items` and `/api/kept` when it opens, when its
// tab is shown again, every 60 seconds while shown, and after a job ends. At the desk, with
// usage installed, it reads usage's `/api/skill-loads` and `/api/status` beside them, and
// asks usage's `/api/pass` once for each count that is old while no pass runs. An act runs as a
// page job: the page sends it, follows the job's status path, and keeps every act's control
// off while one runs. A toast names the command and how it ended, with Undo for Turn off and
// Turn on, else `Show` for the job's lines; a dim line under the act says the same until the
// next act ends. What a job kept goes to the kept lines, not under the act. The page keeps the job's path in the tab's
// `sessionStorage` until the job ends, so after a reload it follows the job again. When a
// job ends the page reads again and sends `CHANGED` on the document, so every loadout
// component reads again too.

import { css, html, LitElement, nothing } from "lit";
import { repeat } from "lit/directives/repeat.js";
import {
  api, confirmRun, gateway, installed, inWindow, kitStyles, listKeys, navigate, popOut, times, toast, WaitClock,
} from "/m/ui/client.js";
import type { FrameElement, ListKeys, SheetLine, TabEvent } from "/m/ui/client.js";

import {
  CHANGED, Feed, parseItem, parseItems, parseJob, parseKeptLines, parseLanes, parseLoads, parseProjects,
  parseReplacePreview, parseSourceDir,
} from "./feed.ts";
import type {
  ItemDetail, ItemsRead, Job, KeptLines, LanesRead, LoadsRead, Projects, ReplacePreview, SourceDir, View, ViewRow,
} from "./feed.ts";
import { addAct, commandOf, copyBackAct, globalOffAct, installAct, jobId, replaceAct, sectionOf } from "./acts-model.ts";
import { ADD_KINDS, ADD_NOTE, BY_NAME, harnessPicker, notListed, pickerOf, UNLISTED } from "./add-model.ts";
import type { HarnessOption, NotListedRow, Picker } from "./add-model.ts";
import { confirmView, replaceRows } from "./confirm-model.ts";
import type { PageAct } from "./acts-model.ts";
import {
  ALL_OF_LOADOUT, filteredView, goneLine, goneLineOf, itemAddress, NOTHING_OPEN, parseRoute,
  narrowed, pathToWrite, PROJECT_LABEL, projectChoices, routeOf, sameAddress, sectionsFor,
  unfilteredLine, withOptions,
} from "./address-model.ts";
import type { Address, FilteredView } from "./address-model.ts";
import {
  actCommand, COPIED, COPIED_MS, COPY, emptyLines, failedLine, fixLine, folderView, footLines,
  GLOBAL_PLACE, GONE, INSTALL_ALL_PLACE, itemPlace, jobPlace, noteGroup, pageState, parseShownOnly, PLACED_PLACE,
  problemPlace, READING, READING_AFTER_MS, REFRESH_MS, SETTINGS_LINK, SETTINGS_ROUTE,
} from "./frame-model.ts";
import { disabledDetail } from "./items-model.ts";
import { followLine, showView } from "./job-model.ts";
import type { Unfollowed } from "./job-model.ts";
import { fromParts, openedGlobal, openedItem, replaceArgv, sentences, whatLines } from "./opened-model.ts";
import type { HarnessLine, OpenedGlobal, OpenedItem } from "./opened-model.ts";
import { COPY_BACK, INSTALL_ALL, placedView, problemsOf } from "./placed-model.ts";
import type { CopyBack, PlacedView, Problem, ProblemAct } from "./placed-model.ts";
import { harnessWord, kindWord } from "./words.ts";
import { jobRefusal, parseKept, startedOf } from "./views.ts";
import type { Kept } from "./views.ts";
import { globalCells, keptView, rowCells, shelf, shelfTables, summaryOf } from "./shelf-model.ts";
import type { KeptView, RowCells, ShelfRow, ShelfSort, ShelfTable } from "./shelf-model.ts";
import {
  countedFrom, gapsLine, hasIndex, itemUseKey, OUTSIDE_LABEL, PassAsk, strayUseKey, uncountedLine, unusedLine, UNUSED,
  USE_LEGEND, useLine, usesOf, ZERO_LEGEND,
} from "./use-model.ts";
import type { SkillUse, Uses, UseTimes } from "./use-model.ts";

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

/** The use lines' days and moments, in the shown zone and clock. */
const USE_TIMES: UseTimes = {
  date: (at) => times.date(at),
  near: (at) => times.near(at, { words: true, sayToday: true }),
};

/** A fresh job id for one press. */
const freshJob = (): string => jobId(crypto.getRandomValues(new Uint8Array(16)));

/** The place of Add's line under its act, while Add is open. */
const ADD_PLACE = "add";

/** The page's title, at the top of its list. */
const TITLE = "Loadout";

/** The needs box's heading, for a screen reader: the box's verdict is its first line. */
const NEEDS_HEADING = "What needs you";

/** The shelf table's columns, in order, the chevron's apart; Loads only with usage. */
const COLUMNS = [
  { key: "item", label: "Item" }, { key: "kind", label: "Kind" }, { key: "does", label: "What it does" },
  { key: "note", label: "Note" }, { key: "changed", label: "Changed" }, { key: "loads", label: "Loads" },
] as const;

/** One failure notice, `line` its summary, as a status a screen reader reads out. */
function failure(line: string, part: string) {
  return html`<div class="failure" role="status" data-line=${part}><moxi-ui-notice kind="failure"
    summary=${line}></moxi-ui-notice></div>`;
}

/** A summary's words, each number in the text's colour and the rest dim. */
function counts(text: string) {
  return text.split(/(\d+)/).map((part, at) => (at % 2 === 1 ? html`<b>${part}</b>` : part));
}

// The list side is drawn with the kit's `kitStyles` in the page's column; the pane keeps
// its own lines. Text tokens only, and the plain marks' state colours.
const STYLES = css`
  :host { display: block; min-width: 0; color: var(--moxi-text); font-family: var(--moxi-font-sans); font-size: 14px;
          line-height: 20px; }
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

  .line { display: flex; justify-content: space-between; align-items: baseline; gap: 14px; min-width: 0; }
  .line > :first-child { min-width: 0; overflow-wrap: anywhere; }
  .line > .r { flex: none; text-align: right; }
  .sm { font-size: 13px; line-height: 18px; }
  .act { flex: none; font-size: 13px; line-height: 18px; color: var(--moxi-text); }
  .act.d { color: var(--moxi-text-dim); }
  /* A problem line with two acts: they stay together at the right, and when the fix
     words would be squeezed beside them they take the line below. */
  .line.pair { flex-wrap: wrap; row-gap: 2px; }
  .line.pair > :first-child { flex: 1 1 260px; }
  .acts { flex: none; margin-left: auto; white-space: nowrap; }
  .acts .act + .act { margin-left: 14px; }
  .cmd { display: flex; justify-content: space-between; align-items: baseline; gap: 14px; padding-top: 2px; }

  /* The list side: the page's column, inside the frame's list. */
  .shelf-list { min-width: 0; }
  moxi-ui-frame[open] .shelf-list { padding: var(--moxi-space-4) 0 var(--moxi-space-5); }
  .moxi-summary moxi-ui-mark { margin-right: 6px; }
  .block { margin-bottom: var(--moxi-space-5); }
  .pad > * { padding: 12px 16px; }
  .pad > * + * { border-top: 1px solid var(--moxi-border); }
  .needs .verdict { display: flex; justify-content: space-between; align-items: baseline; gap: 14px; }
  .needs .verdict > span:first-child { display: inline-flex; align-items: baseline; gap: 8px; min-width: 0; }
  .needs .verdict moxi-ui-mark { align-self: center; }
  .prob .l1 b { font-weight: 600; }
  .note-box > div { display: block; }
  .note-box p + p { margin-top: 2px; }
  .failure { margin-bottom: var(--moxi-space-5); }
  /* The last shelf kept while the view can't be read: every word dim, and no act. */
  .stale { --moxi-text: var(--moxi-text-dim); color: var(--moxi-text-dim); }

  /* A line with a name and its act at the right (a file in the folder no section lists).
     The kind word wraps whole, never inside itself. */
  .ir { display: flex; align-items: baseline; gap: 12px; }
  .ir .nm { flex: 1 1 auto; min-width: 0; overflow-wrap: anywhere; }
  .ir .nm .k { display: inline-block; margin-left: 8px; overflow-wrap: normal; }
  .ir .o { flex: none; text-align: right; font-size: 13px; line-height: 18px; color: var(--moxi-text-dim); }
  .ir .o.add { color: var(--moxi-text); }
  .ir .moxi-button { flex: none; }

  /* The filtered view's line: the project, its menu, and All of loadout at the right. */
  .filt { position: relative; display: flex; flex-wrap: wrap; justify-content: space-between; gap: 4px 14px;
          margin: calc(-1 * var(--moxi-space-2)) 0 var(--moxi-space-5); padding: 0 2px; font-size: 14px;
          line-height: 20px; color: var(--moxi-text-dim); }
  .filt .fl { display: flex; flex-wrap: wrap; row-gap: 4px; min-width: 0; }
  .filt .k { margin-right: 8px; }
  .filt .sep { margin: 0 12px; }
  .filt button.set { color: var(--moxi-text); white-space: nowrap; }
  .filt .v { position: relative; top: 1px; margin-left: 6px; font-size: 15px; line-height: 0; color: var(--moxi-text-dim); }
  .anchor { position: relative; display: inline-block; }
  .menu { position: absolute; z-index: 2; left: 0; top: calc(100% + 8px); width: max-content; min-width: 240px;
          max-width: min(400px, calc(100vw - 32px)); padding: 6px 0; border: 1px solid var(--moxi-border-strong);
          border-radius: 10px; background: var(--moxi-bg); color: var(--moxi-text); white-space: normal; }
  .menu button.it { display: grid; grid-template-columns: 20px 1fr auto; align-items: baseline; width: 100%;
                    padding: 7px 14px; overflow-wrap: anywhere; }
  .menu button.it:hover { background: var(--moxi-bg-hover); }
  .menu .t { padding-left: 16px; color: var(--moxi-text-dim); }

  /* The tool row: Find, Show, Unused, Claude only and the sort, wrapping at every width. */
  .tools .find { flex: 1 1 220px; max-width: 360px; }
  .tool { box-sizing: border-box; flex: none; min-height: 36px; max-width: 100%; padding: 0 var(--moxi-space-3);
          border: 1px solid var(--moxi-border-strong); border-radius: var(--moxi-radius); background: var(--moxi-bg-raised);
          color: var(--moxi-text); font: inherit; font-size: var(--moxi-font-size-sm); }
  .tools .moxi-button { min-height: 36px; }
  .tools .moxi-button[aria-pressed="true"] { background: var(--moxi-selected-soft); border-color: var(--moxi-text-dim);
                                             font-weight: 600; }
  .legend, .use-line { margin: calc(-1 * var(--moxi-space-3)) 0 var(--moxi-space-5); font-size: 13px;
                       color: var(--moxi-text-dim); }
  .use-line + .use-line, .legend + .use-line { margin-top: calc(-1 * var(--moxi-space-4)); }

  /* The shelf: one box per section, one table in it. Item, Kind, What it does, Note,
     Changed and, with usage, Loads; Changed goes first in a box under 960 px, then Kind,
     then What it does. With the pane open, Item and Loads alone, the kind and the note
     on a dim second line of the item's cell. */
  .shelf { --moxi-row-columns: minmax(0, 1.5fr) 128px minmax(0, 3fr) minmax(0, 1.6fr) minmax(0, 1fr); }
  .shelf.used { --moxi-row-columns: minmax(0, 1.5fr) 128px minmax(0, 3fr) minmax(0, 1.6fr) minmax(0, 1fr) 132px; }
  @media (min-width: 721px) {
    @container (max-width: 959px) {
      .shelf { --moxi-row-columns: minmax(0, 1.5fr) 128px minmax(0, 3fr) minmax(0, 1.6fr); }
      .shelf.used { --moxi-row-columns: minmax(0, 1.5fr) 128px minmax(0, 3fr) minmax(0, 1.6fr) 132px; }
      .shelf .c-changed { display: none; }
    }
    @container (max-width: 839px) {
      .shelf { --moxi-row-columns: minmax(0, 1.5fr) minmax(0, 3fr) minmax(0, 1.6fr); }
      .shelf.used { --moxi-row-columns: minmax(0, 1.5fr) minmax(0, 3fr) minmax(0, 1.6fr) 132px; }
      .shelf .c-kind { display: none; }
    }
    @container (max-width: 719px) {
      .shelf { --moxi-row-columns: minmax(0, 1.5fr) minmax(0, 1.6fr); }
      .shelf.used { --moxi-row-columns: minmax(0, 1.5fr) minmax(0, 1.6fr) 132px; }
      .shelf .c-does { display: none; }
    }
    moxi-ui-frame[open] .shelf { --moxi-row-columns: minmax(0, 1fr); }
    moxi-ui-frame[open] .shelf.used { --moxi-row-columns: minmax(0, 1fr) 112px; }
    moxi-ui-frame[open] .shelf :is(.c-kind, .c-does, .c-note, .c-changed) { display: none; }
    moxi-ui-frame[open] .shelf .c-item .sub:not(:empty) { display: block; }
  }
  .shelf .c-item .nm { overflow-wrap: anywhere; }
  .shelf .c-item .sub { display: none; color: var(--moxi-text-dim); font-size: 13px; line-height: 18px; }
  .shelf .c-loads { display: flex; justify-content: flex-end; }
  .shelf moxi-ui-row[data-shelf-row]:focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: -2px; }
  .shelf moxi-ui-row[open] { background: var(--moxi-selected-soft); }
  .shelf moxi-ui-row.dimmed { opacity: .48; }
  .shelf .opened-line { color: var(--moxi-text-dim); font-size: 13px; line-height: 18px; }
  .shelf .moxi-group { border-top: 1px solid var(--moxi-border); }
  .shelf .moxi-labels + .grp-rows > .moxi-group { border-top: 0; }
  .row-use { display: inline-flex; flex: none; align-items: center; gap: 7px; font-size: 12px; line-height: 20px; }
  .row-use.none { color: var(--moxi-text-dim); }
  .row-use moxi-ui-spark { --moxi-spark-width: 60px; --moxi-spark-height: 16px; }
  .vh { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
  .outside { display: flex; flex-wrap: wrap; gap: 4px 16px; margin: 0; padding: 12px 16px; list-style: none;
             font-size: 13px; line-height: 18px; color: var(--moxi-text-dim); }
  .outside li { min-width: 0; overflow-wrap: anywhere; }
  .outside b { font-weight: 400; color: var(--moxi-text); }
  .empty-shelf { margin: 0 0 var(--moxi-space-5); padding: 0 2px; color: var(--moxi-text-dim); }
  .empty-words { margin: var(--moxi-space-3) 0 var(--moxi-space-5); padding: 0 2px; color: var(--moxi-text-dim);
                 line-height: 1.6; }
  .kept-line { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 12px; font-size: 13px; }
  .kept-line .back { display: block; }
  .kept-line .kept-acts { display: flex; gap: 12px; }
  .foot { font-size: 13px; line-height: 18px; padding: 12px 2px 0; color: var(--moxi-text-dim); overflow-wrap: anywhere; }
  .keys { margin-top: 18px; font-size: 12px; color: var(--moxi-text-dim); }

  /* The line under an act once its job ends, what it kept, and what Show opens. */
  .job { padding-top: 6px; font-size: 13px; line-height: 18px; color: var(--moxi-text-dim); }
  .job .line { gap: 18px; }
  .job .more { padding: 4px 0 0 12px; }
  .job .more .p + .p { padding-top: 4px; }
  .job .more .p .w { font-weight: 600; color: var(--moxi-text); }

  /* An opened item or global file in the pane. */
  .det { margin: 5px 0 6px; padding: 8px 0 10px; border-top: 1px solid var(--moxi-border);
         border-bottom: 1px solid var(--moxi-border); font-size: 13px; line-height: 18px; }
  .det .r { display: grid; grid-template-columns: 92px minmax(0, 1fr) auto; gap: 0 14px; padding: 3px 0;
            align-items: baseline; }
  .det .r .k { color: var(--moxi-text-dim); }
  .det .r .f { min-width: 0; overflow-wrap: anywhere; }
  .det .r .f .sub { display: block; color: var(--moxi-text-dim); }
  .det .r .x { color: var(--moxi-text-dim); }
  .det .r .x.act { color: var(--moxi-text); }
  /* A lane's acts: Copy your edit beside Replace, taking a second line when squeezed. */
  .det .r .acts { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 2px 14px; white-space: normal; }
  .det .r .acts .act + .act { margin-left: 0; }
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
  .prob .cf { margin-bottom: 0; }
  .cf .cr { display: grid; grid-template-columns: 76px minmax(0, 1fr); font-size: 13px; line-height: 18px; padding: 3px 0; }
  .cf .cr .k { color: var(--moxi-text-dim); }
  .cf .cr > span { min-width: 0; overflow-wrap: anywhere; }
  .cf .cap { display: block; margin-top: 2px; }
  .pick { font: inherit; color: var(--moxi-text); background: none; border: 1px solid var(--moxi-border);
          border-radius: 7px; padding: 3px 9px; max-width: 100%; }
  .chips { display: flex; flex-wrap: wrap; gap: 6px; }
  .chip { display: inline-flex; gap: 6px; align-items: baseline; padding: 4px 10px; border: 1px solid var(--moxi-border);
          border-radius: 999px; font-size: 13px; line-height: 18px; overflow-wrap: anywhere; }
  .cf .q { font-size: 14px; line-height: 20px; font-weight: 600; padding-bottom: 4px; }
  .cf .btns { display: flex; gap: 18px; align-items: center; padding: 10px 0 2px; }
  .btn { font-size: 14px; line-height: 20px; color: var(--moxi-text); border: 1px solid var(--moxi-border);
         border-radius: 7px; padding: 5px 13px; }
  .lnk { font-size: 14px; line-height: 20px; color: var(--moxi-text-dim); }

  .use-fig { display: inline-block; max-width: 100%; margin-top: 8px; }
  .use-fig moxi-ui-spark { display: block; --moxi-spark-width: 190px; --moxi-spark-height: 36px; }
  .use-fig .ends { display: flex; justify-content: space-between; }
  .cap { font-size: 12px; line-height: 17px; color: var(--moxi-text-dim); }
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
  .form-picker { display: none; }
  .reader { margin-top: 14px; }
  .side { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 16px; margin-top: 14px; }
  .side .form { min-width: 0; }
  .what code { font-size: 12px; }
  .files, .changes { font-size: 13px; color: var(--moxi-text-dim); }
  .files li, .changes li { margin: 3px 0; }

  @media (max-width: 720px) {
    .pad > * { padding: 10px 12px; }
    .ir { gap: 8px; }
    .det .r { grid-template-columns: 76px minmax(0, 1fr) auto; gap: 0 10px; }
    .det .foot { padding-left: 86px; }
    .cf.in { margin-left: 0; }
    .shelf .c-loads { justify-content: flex-start; }
    .pane-head { margin-top: 4px; }
    .form-tabs { display: none; }
    .form-picker { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin-top: 14px; }
  }
`;

export class LoadoutPage extends LitElement {
  static styles = [kitStyles, STYLES];

  static properties = {
    route: { type: String },
  };

  route = "";

  #view: Feed<View> | null = null;
  #dir: Feed<SourceDir> | null = null;
  #facts: Feed<ItemsRead> | null = null;
  #keptLines: Feed<KeptLines> | null = null;
  /** usage's count of skill loads and the lanes it reads: null without usage, and on the
   * phone, which usage's reads don't reach. */
  #loads: Feed<LoadsRead> | null = null;
  #lanes: Feed<LanesRead> | null = null;
  #passAsk = new PassAsk();
  #detail: { key: string; feed: Feed<ItemDetail> } | null = null;
  #keys: ListKeys | null = null;
  /** What each drawn shelf row opens, by its `data-shelf-row`. */
  #addresses = new Map<string, Address>();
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
  /** The shelf section a retired `kind/<section>/<kind>` address names, scrolled to once
   * it is drawn. */
  #scrollTo: string | null = null;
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
    if (installed("usage") && !gateway()) {
      this.#loads = new Feed<LoadsRead>(() => api("usage", "api/skill-loads"), parseLoads, () => {
        changed();
        void this.#askPass();
      });
      this.#lanes = new Feed<LanesRead>(() => api("usage", "api/status"), parseLanes, changed);
    }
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
    for (const feed of [this.#view, this.#dir, this.#facts, this.#keptLines, this.#loads, this.#lanes, this.#detail?.feed,
      this.#job, this.#projects, this.#preview?.feed]) feed?.close();
    this.#preview = null;
    this.#projects = null;
    this.#view = this.#dir = null;
    this.#facts = this.#keptLines = null;
    this.#loads = this.#lanes = null;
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
    // A retired `kind/<section>/<kind>` address opens the shelf at that section's heading.
    if (view !== null && view.problem === null && this.#at.piece === "kind" && goneLineOf(this.#at, view) === null) {
      this.#scrollTo = this.#at.section === "user" ? "yours" : `project:${this.#at.section}`;
      this.#setAt({ piece: "page" });
    }
    if (view !== null) {
      const invalidShow = this.#at.show !== undefined && !view.harnesses.includes(this.#at.show);
      const invalidAs = this.#at.as !== undefined && (!view.harnesses.includes(this.#at.as)
        || (this.#at.piece !== "item" && this.#at.piece !== "global"));
      const invalidOnly = this.#at.only === "unused" && this.#neverCounts();
      if (invalidShow || invalidAs || invalidOnly) {
        const clean = { ...this.#at };
        if (invalidShow) clean.show = undefined;
        if (invalidAs) delete clean.as;
        if (invalidOnly) clean.only = undefined;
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
    if (this.#scrollTo !== null) {
      const section = this.renderRoot.querySelector(`[data-shelf-section="${CSS.escape(this.#scrollTo)}"]`);
      if (section !== null) {
        this.#scrollTo = null;
        section.scrollIntoView({ block: "start" });
      }
    }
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
    void this.#loads?.refresh();
    void this.#lanes?.refresh();
    void this.#detail?.feed.refresh();
    if (this.#filter !== null) void this.#projects?.refresh();
  }

  /** Nothing here can say a skill went unused: no usage, or no index of its own to count
   * from. A count that isn't whole now may be at the next read. */
  #neverCounts(): boolean {
    const loads = this.#loads;
    return loads === null || loads.gone || (loads.value !== null && !hasIndex(loads.value));
  }

  /** Each skill's use, joined over the whole view, or null while it isn't known. */
  #uses(view: View): Uses | null {
    const loads = this.#loads;
    if (loads === null || loads.gone) return null;
    return usesOf(view, this.#facts?.value ?? null, loads.value);
  }

  /** Asks usage for a pass over the transcripts when its count is old, then reads the count
   * again, which says the pass runs. */
  async #askPass(): Promise<void> {
    const loads = this.#loads;
    if (loads === null || loads.failure !== null || loads.value === null || !this.#passAsk.due(loads.value)) return;
    await api("usage", "api/pass", {});
    if (this.#loads === loads) void loads.refresh();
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

  /** With the page filtered, nothing open is the filtered view's address. The lens and the
   * filter stay as they are unless `address` sets or ends them. */
  #rest(address: Address): Address {
    const opened = address.piece === "page" && this.#filter !== null
      ? { ...address, piece: "project" as const, key: this.#filter } : address;
    return withOptions(opened, this.#at);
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

  /** The shelf's rows, in order: each takes the focus the list keys move. */
  #rows(): HTMLElement[] {
    return [...this.renderRoot.querySelectorAll<HTMLElement>("moxi-ui-row[data-shelf-row]")];
  }

  #active(): Element | null {
    return this.renderRoot instanceof ShadowRoot ? this.renderRoot.activeElement : document.activeElement;
  }

  #moveRow(by: number): void {
    const rows = this.#rows();
    if (rows.length === 0) return;
    const active = rows.indexOf(this.#active() as HTMLElement);
    rows[(active < 0 ? (by > 0 ? 0 : rows.length - 1) : (active + by + rows.length) % rows.length)].focus();
  }

  /** Enter on a row: its item opens in the pane, or the pane closes while it reads it. */
  #pressRow(): void {
    const row = this.#active();
    const address = row === null ? undefined : this.#addresses.get(row.getAttribute("data-shelf-row") ?? "");
    if (row !== null && address !== undefined) this.#toggleRow(address, row.hasAttribute("open"), row);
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
      return html`<div class="moxi-page">${this.#header(null, false)}${failure(failedLine(feed.failure?.why ?? ""), "failed")}</div>`;
    }
    const view = feed.value!;
    const dir = this.#dir?.value ?? null;
    const typed = view.note !== null;
    const note = noteGroup(view);
    const notes = footLines(view, dir);
    // A read that fails after one that didn't: a failure notice each, and under the view's
    // the last shelf, dim and with no act.
    const failures: string[] = [];
    if (feed.failure !== null) failures.push(failedLine(feed.failure.why));
    if (this.#facts?.failure !== null && this.#facts?.failure !== undefined) {
      failures.push(failedLine(this.#facts.failure.why));
    }
    const stale = feed.failure !== null;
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
    const uses = this.#uses(view);
    if (uses === null && this.#sort === "used") this.#sort = "az";
    const ctx: Ctx = { view, typed, opened, openAt, confirm, places, uses };
    const shelfView = filtered === null ? view : narrowed(view, sectionsFor(filtered.project, view));
    const shown = shelf(shelfView, this.#facts?.value ?? null, {
      find: this.#find, show: this.#at.show ?? null, only: this.#at.only ?? null, sort: this.#sort, uses,
    });
    const label = this.#paneLabel();
    const summary = summaryOf(shelfView, problems.length, shown.claude_only);
    return html`<moxi-ui-frame back="Loadout" label=${label} @moxi-pane-close=${() => this.#open(NOTHING_OPEN)}>
      <div class="shelf-list moxi-page">
        ${this.#header(summary, !gateway() && !inWindow())}
        ${filtered !== null ? this.#filterLine(filtered, listed ?? [], view) : nothing}
        ${failures.map((line) => failure(line, "failed"))}
        <div class=${stale ? "stale" : ""} ?inert=${stale}>${this.#shelfList(state, shown, placed, note, dir, ctx)}
        ${this.#jobsAt(null, ctx) /* noqa: MX7 -- jobs at a place */}</div>
        ${notes.map((line) => html`<p class="foot" data-line="foot" role="status">${line}</p>`)}
        ${this.#keys?.line ? html`<p class="keys">${this.#keys.line}</p>` : nothing}
      </div>
      <div slot="pane" class="pane">${this.#pane(ctx, dir)}</div>
    </moxi-ui-frame>`;
  }

  /** The header: `Loadout`, the summary of its counts, and at the right `Add…` (at the desk)
   * and `Settings › loadout`. */
  #header(summary: string | null, canAct: boolean) {
    return html`<header class="moxi-header" data-part="header">
      <div><h1 class="moxi-title">${TITLE}</h1>${summary !== null
        ? html`<p class="moxi-summary" data-line="summary">${counts(summary)}</p>` : nothing}</div>
      <div class="moxi-header-acts">${canAct ? html`<button class="moxi-button" type="button" data-action="add"
        @click=${(event: Event) => this.#openPane({ piece: "add", kind: null, name: null }, event.currentTarget as Element)}><moxi-ui-icon
        name="add"></moxi-ui-icon>Add…</button>` : nothing}${this.#settingsLink("moxi-button moxi-quiet")}</div>
    </header>`;
  }

  #shelfList(state: string, shown: ReturnType<typeof shelf>, placed: PlacedView | null,
             note: ReturnType<typeof noteGroup>, dir: SourceDir | null, ctx: Ctx) {
    const view = ctx.view;
    const canAct = !gateway() && !inWindow();
    const shownHarness = this.#at.show;
    const kept = keptView(this.#keptLines?.value?.kept ?? [], view.home, view.folder);
    const empty = state === "empty" ? emptyLines(view) : null;
    this.#addresses = new Map();
    return html`
      ${note !== null ? html`<section class="moxi-box pad block note-box" data-group="note" aria-label=${note.label}><div>
        <div class="line"><span class="h" data-line="note-heading">${note.heading}</span><span class="r d sm">${note.aside}</span></div>
        <p class="d" data-line="note">${note.note}</p><p class="d" data-line="note-last">${note.last}</p>
      </div></section>` : nothing}
      ${state === "problem" ? html`<div class="failure" role="status" data-line="problem"><moxi-ui-notice kind="failure"
        summary=${view.problem ?? ""}></moxi-ui-notice></div>` : nothing}
      ${placed !== null ? this.#placed(placed, ctx) : nothing}
      ${kept.length > 0 ? html`<div class="moxi-box pad block" data-part="kept">${kept.map((line) => this.#keptLine(line, canAct))}</div>`
        : nothing}
      ${dir !== null && this.#filter === null ? this.#folder(view, dir, state === "empty", ctx) : nothing}
      <div class="moxi-toolbar tools" data-part="tools">
        <input class="find" type="search" placeholder="Find" aria-label="Find" .value=${this.#find}
          @input=${(event: Event) => { this.#find = (event.target as HTMLInputElement).value; this.requestUpdate(); }}>
        <select class="tool" aria-label="Show" .value=${this.#at.show ?? ""} @change=${(event: Event) => {
          const show = (event.target as HTMLSelectElement).value;
          const next = { ...this.#at };
          next.show = show === "" ? undefined : show;
          this.#open(next);
        }}><option value="" ?selected=${this.#at.show === undefined}>Show: all</option>${view.shown.map((harness) => html`<option
          value=${harness} ?selected=${harness === this.#at.show}>Show: what ${
          harnessWord(harness)} gets</option>`)}</select>
        ${shown.unused !== null && (shown.unused.count > 0 || this.#at.only === "unused") ? html`<button class="moxi-button"
          type="button" data-action="only-unused" aria-pressed=${this.#at.only === "unused" ? "true" : "false"}
          @click=${() => this.#filterTo("unused")}>Unused ${shown.unused.count}</button>` : nothing}
        <button class="moxi-button" type="button" data-action="only-claude" aria-pressed=${this.#at.only === "claude" ? "true" : "false"}
          @click=${() => this.#filterTo("claude")}>Claude only ${shown.claude_only}</button>
        <select class="tool sort" aria-label="Sort" .value=${this.#sort} @change=${(event: Event) => {
          this.#sort = (event.target as HTMLSelectElement).value as ShelfSort; this.requestUpdate();
        }}><option value="az">A to Z</option><option value="changed">Recently changed</option>${
          ctx.uses !== null ? html`<option value="used">Most used</option>` : nothing}</select>
      </div>
      ${shownHarness !== undefined && shown.lens !== null ? html`<p class="legend">${harnessWord(shownHarness)} gets ${
        shown.lens.given} of your ${shown.lens.of} skills. Dimmed items are not given to it.</p>` : nothing}
      ${state === "up" && this.#at.only === "unused" && shown.unused !== null ? html`<p class="use-line" data-line="unused">${
        unusedLine(shown.unused.count, shown.unused.description_chars.toLocaleString())  /* noqa: MX7 -- a count, not a time */}</p>`
        : nothing}
      ${state === "empty" && empty !== null ? html`<moxi-ui-empty icon="project" line=${empty.line}
        data-line="empty"></moxi-ui-empty><p class="empty-words" data-line="empty-words">${empty.parts.map(
        (part) => part.code ? html`<code>${part.text}</code>` : part.text)}</p>` : nothing}
      ${state === "up" ? html`
        ${shelfTables(shown).map((table) => this.#shelfTable(table, ctx))}
        ${shown.rows.length === 0 ? html`<p class="empty-shelf">No items match.</p>` : nothing}
        ${this.#useLegend(ctx.uses)}
        ${this.#outsideUse(ctx.uses)}
      ` : nothing}`;
  }

  /** One section of the shelf: its heading and count, and one box with its table: the
   * column labels, then its rows, by group with a group's heading row where it has one. */
  #shelfTable(table: ShelfTable, ctx: Ctx) {
    const used = ctx.uses !== null;
    const id = `shelf-${table.key}`;
    const single = table.groups.length === 1 && table.groups[0].name === null ? table.groups[0].key : null;
    return html`<section class="moxi-section" data-shelf-table=${table.key} data-shelf-section=${single ?? nothing}
        aria-labelledby=${id}>
      <div class="moxi-section-head"><h2 id=${id}>${table.label}</h2><span class="moxi-chip moxi-count"
        data-line="count">${table.count}</span></div>
      <div class="moxi-box"><div class="moxi-table shelf ${used ? "used" : ""}" role="table" aria-labelledby=${id}>
        <div class="moxi-labels" role="row">${COLUMNS.filter((column) => used || column.key !== "loads").map((column) =>
          html`<div role="columnheader" class="c-${column.key} ${column.key === "loads" ? "moxi-num" : ""}">${
            column.label}</div>`)}<div role="columnheader"><span class="moxi-visually-hidden">Open</span></div></div>
        ${table.global ? this.#globalRow(ctx) : nothing}
        ${table.groups.map((group) => group.name === null
          ? repeat(group.rows, (row) => row.key, (row) => this.#shelfRow(row, used))
          : html`<div class="grp-rows" role="rowgroup" data-shelf-section=${group.key}><div class="moxi-group"
              role="row"><div role="cell"><moxi-ui-icon name=${table.key === "projects" ? "project" : "service"}></moxi-ui-icon>${
              group.name}<span class="moxi-chip moxi-count">${group.rows.length}</span></div></div>${
              repeat(group.rows, (row) => row.key, (row) => this.#shelfRow(row, used))}</div>`)}
      </div></div>
    </section>`;
  }

  /** The global instructions' row, first in Yours. */
  #globalRow(ctx: Ctx) {
    const cells = globalCells(ctx.view);
    return this.#tableRow("global", { piece: "global" }, cells, { open: this.#at.piece === "global", dimmed: false,
                                                                 used: ctx.uses !== null, use: null, sub: "" });
  }

  #shelfRow(row: ShelfRow, used: boolean) {
    const address: Address = row.stray === null
      ? { piece: "item", section: row.scope, kind: row.kind, name: row.name }
      : { piece: "stray", harness: row.stray.harness, name: row.name };
    const open = this.#at.piece === address.piece && (address.piece === "item"
      ? this.#at.piece === "item" && this.#at.section === address.section && this.#at.kind === address.kind
        && this.#at.name === address.name
      : this.#at.piece === "stray" && this.#at.harness === address.harness && this.#at.name === address.name);
    const cells = rowCells(row);
    return this.#tableRow(row.key, address, cells, { open, dimmed: row.dimmed, used, use: row.use,
                                                    sub: [cells.kind, cells.note].filter((part) => part !== "").join(" · ") });
  }

  /** One row of the shelf, `key` its `data-shelf-row`: its cells, and what it opens under
   * its line, the words the narrow list leaves out. Its chevron and its line open the item
   * in the pane, or close the pane while it reads the item. The row takes the focus the
   * list keys move, but no tab stop: its chevron is its one. */
  #tableRow(key: string, address: Address, cells: RowCells,
            { open, dimmed, used, use, sub }: { open: boolean; dimmed: boolean; used: boolean; use: SkillUse | null;
                                                sub: string }) {
    this.#addresses.set(key, address);
    const changed = cells.changed === null ? "" : this.#changedDate(cells.changed);
    const said = [cells.does, cells.changed === null ? "" : this.#changed(cells.changed)].filter((part) => part !== "");
    return html`<moxi-ui-row layout="table" toggles tabindex="-1" class=${dimmed ? "dimmed" : ""} data-shelf-row=${key}
        name=${cells.name} ?open=${open} @moxi-row-toggle=${(event: Event) => this.#toggleRow(address, open,
                                                                                               event.currentTarget as Element)}>
      <div slot="cell" role="cell" class="c-item"><span class="nm">${cells.name}</span><span class="sub">${sub}</span></div>
      <div slot="cell" role="cell" class="c-kind" data-label="Kind">${cells.kind}</div>
      <div slot="cell" role="cell" class="c-does">${cells.does}</div>
      <div slot="cell" role="cell" class="c-note">${cells.note}</div>
      <div slot="cell" role="cell" class="c-changed" data-label="Changed">${changed}</div>
      ${used ? html`<div slot="cell" role="cell" class="c-loads moxi-num" data-label="Loads">${this.#rowUse(use)}</div>` : nothing}
      ${said.length > 0 ? html`<p class="opened-line" data-line="row-opened">${said.join(" · ")}</p>` : nothing}
    </moxi-ui-row>`;
  }

  /** A row's chevron or line: the item opens in the pane, from the row; or, while the pane
   * reads it, the pane closes. */
  #toggleRow(address: Address, open: boolean, row: Element): void {
    if (open) this.#frame()?.requestClose();
    else this.#openPane(address, row);
  }

  /** Turns the filter `only` on, or off when it is on. */
  #filterTo(only: "unused" | "claude"): void {
    this.#open({ ...this.#at, only: this.#at.only === only ? undefined : only });
  }

  #rowUse(use: SkillUse | null) {
    if (use === null) return nothing;
    if (use.unused) return html`<span class="row-use none" data-part="use">${UNUSED}</span>`;
    return html`<span class="row-use" data-part="use"><moxi-ui-spark min="0" values=${use.counts.join(",")}></moxi-ui-spark>
      <span>${use.loads}<span class="vh"> loads in 30 days</span></span></span>`;
  }

  /** What the counts cover and what the count did not read, under the tables: usage's
   * answer comes after the rows are drawn, so above them it would move a row under a click. */
  #useLegend(uses: Uses | null) {
    const read = this.#loads === null || this.#loads.gone ? null : this.#loads.value;
    if (read === null) return nothing;
    const gaps = gapsLine(read, USE_TIMES, uses?.uncounted ?? []);
    return html`${uses !== null ? html`<p class="use-line" data-line="use-legend">${
      uses.complete ? `${USE_LEGEND} ${ZERO_LEGEND}` : USE_LEGEND}</p>` : nothing}
      ${gaps !== null ? html`<p class="use-line" data-line="use-gaps">${gaps.split("`").map((part, at) =>
        at % 2 === 1 ? html`<code>${part}</code>` : part)}</p>` : nothing}`;
  }

  /** The skills harnesses loaded that no row on the shelf holds, Codex's own among them, on
   * the whole shelf only: a filter or a project leaves them out, and Find keeps the names it matches. */
  #outsideUse(uses: Uses | null) {
    if (uses === null || this.#at.only !== undefined || this.#filter !== null) return nothing;
    const find = this.#find.trim().toLowerCase();
    const rows = uses.outside.filter((row) => row.name.toLowerCase().includes(find));
    return rows.length === 0 ? nothing : html`<section data-shelf-section="outside"><div class="section-head"><h2>${
      OUTSIDE_LABEL}</h2></div><ul class="outside">${rows.map((row) => html`<li><b>${row.name}</b> ${row.loads}</li>`)}</ul>
      </section>`;
  }

  /** A skill's use in the pane: the line, the figure with its first and last day, the
   * harnesses whose loads are counted, and those it stands in whose loads are not. */
  #paneUse(uses: Uses | null, at: Extract<Address, { piece: "item" | "global" | "stray" }>, kind: string) {
    if (uses === null || at.piece === "global") return nothing;
    const key = at.piece === "item" ? itemUseKey(at.section, at.kind, at.name) : strayUseKey(at.harness, kind, at.name);
    const use = uses.skills.get(key) ?? null;
    const uncounted = uses.uncountedOf.get(key) ?? [];
    if (use === null && uncounted.length === 0) return nothing;
    const from = use === null ? null : countedFrom(this.#loads?.value?.harnesses ?? null, this.#lanes?.value?.lanes ?? []);
    return html`<section data-part="pane-use"><h3>Use, last 30 days</h3>${
      use !== null ? html`<p>${useLine(use, USE_TIMES)}</p>` : nothing}
      ${use !== null && use.loads > 0 ? html`<div class="use-fig"><moxi-ui-spark min="0" values=${use.counts.join(",")}
        label="Loads a day, last 30 days"></moxi-ui-spark><div class="ends cap"><span>${
        USE_TIMES.date(uses.days[0])}</span><span>${USE_TIMES.date(uses.days[uses.days.length - 1])}</span></div></div>` : nothing}
      ${from !== null ? html`<p class="cap">${from}</p>` : nothing}
      ${uncounted.length > 0 ? html`<p class="cap" data-line="pane-uncounted">${uncountedLine(uncounted)}</p>` : nothing}</section>`;
  }

  #changed(at: string): string {
    return this.#changedWords(at, { start: false });
  }

  /** The Changed cell: `3 days ago`, or nothing for a stamp that can't be read. */
  #changedDate(at: string): string {
    try {
      return times.date(at, { words: true });
    } catch {
      return "";
    }
  }

  /** `changed 3 days ago`, or `Changed 3 days ago` to start a sentence. */
  #changedWords(at: string, { start }: { start: boolean }): string {
    const word = start ? "Changed" : "changed";
    try {
      return `${word} ${times.date(at, { words: true })}`;
    } catch {
      return word;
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
      if (at.kind === null) {
        return html`${this.#paneHeader("Add to loadout")}${this.#unlistedChips(dir, ctx)}${this.#addByName(picker, ctx)}`;
      }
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
    const opened = canAct ? ctx.opened : null;
    const hasFrom = at.piece === "item" && opened !== null;
    const owner = at.piece === "item" ? (at.section === "user" ? "Yours" : `Held by ${at.section}`)
      : at.piece === "stray" ? `${harnessWord(at.harness)} folder` : "Yours";
    const item = at.piece !== "item" ? null : ctx.view.items.find((one) => one.scope === at.section
      && one.kind === at.kind && one.name === at.name) ?? null;
    // A hook, permission rule or MCP server is an entry loadout writes, with no document.
    const entry = at.piece === "item" && at.kind !== "skill" && at.kind !== "agent";
    const what = item === null ? [] : whatLines(item, ctx.view.home);
    const selected = at.as ?? "source";
    const forms = [...detail.forms.map((form) => ({ key: form.harness, label: harnessWord(form.harness), text: form.text,
      syntax: form.syntax })),
    ...detail.parts.map((part) => ({ key: part.harness, label: harnessWord(part.harness), text: part.text,
      syntax: "markdown" }))];
    const documents = [{ key: "source", label: at.piece === "global" ? "Combined" : "Source", text: detail.text,
      syntax: detail.syntax }, ...forms];
    const document = documents.find((one) => one.key === selected) ?? documents[0];
    // In the window, an agent's and the global instructions' forms stand side by side.
    const sideBySide = inWindow() && forms.length > 1
      && (at.piece === "global" || (at.piece === "item" && at.kind === "agent"));
    const changedAt = detail.commits[0]?.at ?? null;
    const summary = [owner, changedAt !== null ? this.#changedWords(changedAt, { start: true }) : null,
      detail.description_chars > 0 ? `${detail.description_chars.toLocaleString()} description characters` : null]  // noqa: MX7 -- a count, not a time
      .filter((part): part is string => part !== null).join(". ");
    const kept = at.piece !== "item" ? [] : keptView(this.#keptLines?.value?.kept ?? [], ctx.view.home, ctx.view.folder)
      .filter((line) => line.kind === at.kind && line.name === at.name);
    return html`${this.#paneHeader(detail.name)}<p class="facts" data-line="facts">${summary}.</p>
      ${detail.description !== null ? html`<h3>When agents load it</h3><p>${detail.description}</p>` : nothing}
      ${this.#paneUse(ctx.uses, at, detail.kind)}
      ${detail.forms.length > 0 ? html`<h3>Harnesses</h3>${detail.forms.map((form) => {
        const borrowing = disabledDetail(form);
        const reason = borrowing === null ? form.reason : hasFrom ? "disabled" : borrowing;
        return html`<div class="lane" data-lane=${form.harness}>
          <span class="harness">${harnessWord(form.harness)}</span><span class="lane-main"><b>${form.form ?? "not given"}</b>${
            form.state !== "ok" ? html` · ${form.state.replaceAll("-", " ")}` : nothing}${form.target !== null
              ? html`<span class="loss">${form.target}</span>` : nothing}${reason !== ""
                ? html`<span class="loss">${reason}</span>` : nothing}${form.losses.map((loss) => html`<span class="loss">Lost in conversion: ${loss}</span>`)}${
            kept.filter((line) => line.harness === form.harness).map((line) => this.#keptLine(line, canAct))}</span>
        </div>`;
      })}` : nothing}
      ${hasFrom ? this.#opened(opened,
        JSON.stringify([at.section, at.kind, at.name]), ctx) : nothing}
      ${canAct && at.piece === "global" ? this.#openedGlobal(openedGlobal(ctx.view), ctx) : nothing}
      ${canAct && at.piece === "stray" ? this.#moveInPart(at, detail.kind) : nothing}
      ${entry && what.length > 0 ? html`<h3>${detail.kind === "hook" ? "Hook from loadout.toml" : "What it writes"}</h3>
        <div class="what" data-part="what">${what.map((line) => html`<div
        class="lane"><span class="harness">${line.label}</span><code class="lane-main">${line.text}</code></div>`)}</div>` : nothing}
      ${!entry && !sideBySide && documents.length > 1 ? html`<moxi-ui-tabs class="form-tabs" label="Read it as" @moxi-tab-select=${(event: CustomEvent<TabEvent>) => {
        if (event.detail.key !== null) this.#readAs(event.detail.key);
      }}>${documents.map((one) => html`<moxi-ui-tab key=${one.key} ?selected=${one.key === document.key}>${
        one.label}</moxi-ui-tab>`)}</moxi-ui-tabs>
        <label class="form-picker">Read it as <select class="pick" @change=${(event: Event) => {
          this.#readAs((event.target as HTMLSelectElement).value);
        }}>${documents.map((one) => html`<option value=${one.key} ?selected=${one.key === document.key}>${
          one.label}</option>`)}</select></label>` : nothing}
      ${detail.files.length > 0 ? html`<h3>Files</h3><ul class="files">${detail.files.map((file) => html`<li>${
        file.path} · ${this.#bytes(file.size_bytes)}</li>`)}${detail.more_files > 0 ? html`<li>and ${detail.more_files} more</li>` : nothing}</ul>` : nothing}
      ${detail.commits.length > 0 ? html`<h3>Changes</h3><ul class="changes">${detail.commits.map((commit) => html`<li>${
        times.date(commit.at, { words: true })} · ${commit.subject}</li>`)}${detail.older_commits > 0
          ? html`<li>and ${detail.older_commits} older</li>` : nothing}</ul>` : nothing}
      ${entry ? nothing : sideBySide ? html`<div class="side" data-part="side-by-side">${forms.map((one) => html`<div
        class="form" data-form=${one.key}><h3>${one.label}</h3>${one.text !== null
          ? this.#documentText(one.text, one.syntax, { contents: false }) : html`<p class="d">not given</p>`}</div>`)}</div>`
        : html`<div class="reader">${this.#documentText(document.text ?? "", document.syntax, { contents: true })}</div>`}`;
  }

  /** A document or form: TOML (a Codex agent) as it is, in a code block; Markdown rendered. */
  #documentText(text: string, syntax: string, { contents }: { contents: boolean }) {
    return syntax === "toml" ? html`<pre data-syntax="toml">${text}</pre>`
      : html`<moxi-ui-markdown ?show-contents=${contents} .text=${text}></moxi-ui-markdown>`;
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

  /** The act that moves a stray into the loadout, or why it can't be. */
  #moveInPart(at: Extract<Address, { piece: "stray" }>, kind: string) {
    const why = this.#facts?.value?.strays.find((one) => one.harness === at.harness && one.kind === kind
      && one.name === at.name)?.not_taken ?? null;
    return why !== null ? html`<p class="d" data-line="not-taken">It can't move into your loadout: ${why}.</p>`
      : html`<p><button class="btn" type="button" @click=${() => void this.#moveIn(at)}>
        Move into your loadout…</button></p>`;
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

  /** `Copy your edit into the folder`, beside the problem's Replace: it runs at once,
   * since what it writes over in the folder is kept. */
  #copyBackButton(copyBack: CopyBack | null, typed: boolean, place: string | null, classes = "act") {
    if (copyBack === null || typed) return nothing;
    return html`<button type="button" class=${classes} data-action="copy-back" ?disabled=${this.#busy}
      @click=${() => void this.#act(copyBackAct(copyBack.id, sectionOf(copyBack.section), freshJob()), place)}>${
      COPY_BACK}</button>`;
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
    return html`<section class="moxi-box pad block needs" data-group="placed" aria-labelledby="placed-verdict">
      <div>
      <h2 class="moxi-visually-hidden">${NEEDS_HEADING}</h2>
      <div class="verdict" id="placed-verdict"><span><moxi-ui-mark plain state=${fine ? "done" : "yours"}
        ></moxi-ui-mark><span class=${placed.heavy ? "moxi-need" : ""} data-line="verdict">${placed.verdict}</span></span>${
        allAtVerdict ? this.#actButton(INSTALL_ALL, typed, INSTALL_ALL_PLACE, ctx) : nothing}</div>
      ${allAtVerdict && typed ? this.#command(INSTALL_ALL, "install-all") : nothing}
      ${allAtVerdict ? this.#jobsAt(INSTALL_ALL_PLACE, ctx) /* noqa: MX7 -- jobs at a place */ : nothing}
      ${fine ? this.#jobsAt(PLACED_PLACE, ctx) /* noqa: MX7 -- jobs at a place */ : nothing}
      </div>
      ${repeat(placed.problems, (problem) => problem.key, (problem) => this.#problem(problem, ctx))}
      ${fine ? nothing : html`<div><div class="line counts sm"><span class="d" data-line="others">${placed.others ?? ""}</span>${
        allAtVerdict ? nothing : this.#actButton(INSTALL_ALL, typed, INSTALL_ALL_PLACE, ctx, { quiet: true })}</div>
        ${!allAtVerdict && typed ? this.#command(INSTALL_ALL, "install-all") : nothing}
        ${allAtVerdict ? nothing : this.#jobsAt(INSTALL_ALL_PLACE, ctx) /* noqa: MX7 -- jobs at a place */}
        ${this.#jobsAt(PLACED_PLACE, ctx) /* noqa: MX7 -- jobs at a place */}</div>`}
    </section>`;
  }

  #problem(problem: Problem, ctx: Ctx) {
    const typed = ctx.typed;
    const place = problemPlace(problem.key);
    const twoActs = problem.copy === null && problem.copyBack !== null && !typed;
    return html`<div class="prob" data-problem=${problem.key} data-word=${problem.word}>
      <div class="line l1"><span data-line="sentence">${problem.sentence}</span><b class="r" data-line="word">${problem.word}</b></div>
      <p class="d sm" data-line="where">${problem.where}</p>
      <div class=${twoActs ? "line sm pair" : "line sm"}><span class="d" data-line="fix">${fixLine(problem, { typed })}${problem.fixNote !== null
        ? html` <span class="d" data-line="fix-note">${problem.fixNote}</span>` : nothing}</span>${
        problem.copy !== null ? this.#copyButton(`copy:${problem.key}`, problem.copy)
          : twoActs ? html`<span class="acts">${this.#copyBackButton(problem.copyBack, typed, place)}${
            this.#actButton(problem.act, typed, place, ctx)}</span>`
          : this.#actButton(problem.act, typed, place, ctx)}</div>
      ${typed && problem.copyBack !== null ? this.#typed(copyBackAct(problem.copyBack.id, sectionOf(problem.copyBack.section), "").argv,
                                                           `${problem.key}:copy-back`) : nothing}
      ${typed ? this.#command(problem.act, problem.key) : nothing}
      ${ctx.confirm !== null && ctx.confirm.problem === problem.key ? this.#confirm(ctx.confirm, ctx, place, NOTHING_OPEN) : nothing}
      ${this.#jobsAt(place, ctx) /* noqa: MX7 -- jobs at a place */}
    </div>`;
  }

  // -- Folder ----------------------------------------------------------------------------------

  #folder(view: View, dir: SourceDir | null, empty: boolean, ctx: Ctx) {
    const folder = folderView(view, dir, { empty });
    if (folder === null) return nothing;
    const canAct = !gateway() && !inWindow();
    return html`<section class="moxi-section" data-group="folder" aria-labelledby="folder-head">
      <div class="moxi-section-head"><h2 id="folder-head">Folder</h2></div>
      <div class="moxi-box pad"><div><p><span data-line="folder">${folder.path}</span>${folder.line !== null
        ? html`<span class="d" data-line="uncommitted">  ${folder.line}</span>` : nothing}</p>
        ${folder.names !== null ? html`<p class="d sm" data-line="names">${folder.names}</p>` : nothing}</div>
      ${notListed(dir, ctx.view).map((row) => html`<div class="ir" data-unlisted=${row.key}><span class="nm">${
        row.name}<span class="k d">${row.line}</span></span>${canAct && !ctx.typed ? html`<button type="button"
          class="moxi-button moxi-small" data-action="list-it" @click=${(event: Event) => this.#openPane(
            { piece: "add", kind: row.kind, name: row.name }, event.currentTarget as Element)}>List it…</button>`
          : nothing}</div>`)}
    </div></section>`;
  }

  /** `Settings › loadout`: the shell's Settings page, at loadout's part. */
  #settingsLink(classes: string) {
    return html`<a class=${classes} href=${`/m/ui/${SETTINGS_ROUTE}`} data-action="settings"
      @click=${(event: MouseEvent) => {
        if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        navigate("ui", SETTINGS_ROUTE);
      }}>${SETTINGS_LINK}</a>`;
  }

  /** One kept line: what was kept and where, the way back with `Copy`, and Dismiss. */
  #keptLine(line: KeptView, canAct: boolean) {
    return html`<div class="kept-line" data-kept=${line.copy}><span><span data-line="kept">${line.text}</span>
      <span class="back d">${line.before !== null ? `${line.before} ` : ""}<code data-line="back">${line.back}</code> ${
        line.after}</span></span><span class="kept-acts">${canAct ? html`${this.#copyButton(`back:${line.copy}`, line.back)}
        <button class="act d" type="button" data-action="dismiss" @click=${() => void this.#dismissKept(line.copy)}>Dismiss</button>`
        : nothing}</span></div>`;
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
      ${this.#jobsAt(place, ctx) /* noqa: MX7 -- jobs at a place */}
    </div>`;
  }

  #harnessLine(line: HarnessLine, typed: boolean, opened: OpenedItem, ctx: Ctx) {
    const sub = sentences([line.why, ...line.notes]);
    // A line that can be replaced offers Replace, which opens its confirm under the line;
    // else its toggle. An edited copy offers Copy your edit into the folder before either.
    const replace = line.replace;
    const toggle = replace === null ? line.toggle : null;
    const argv = line.replace !== null ? replaceArgv(line.replace) : toggle?.act.argv ?? null;
    return html`<div class="r" data-harness=${line.harness}><span class="k">${line.label}</span><span class="f">${
      html`<span class=${line.tone === "heavy" ? "h" : ""} data-line="word">${line.word}</span>`}${
      line.where !== null ? html` <span class="d" data-line="where">· ${line.where}</span>` : nothing}${
      sub !== null ? html`<span class="sub" data-line="why">${sub}</span>` : nothing}${
      typed && argv !== null ? this.#typed(argv, `${line.harness}:act`) : nothing}${
      typed && line.copyBack !== null ? this.#typed(copyBackAct(line.copyBack.id, sectionOf(line.copyBack.section), "").argv,
                                                    `${line.harness}:copy-back`) : nothing}</span>${
      typed ? html`<span></span>` : html`<span class="acts">${this.#copyBackButton(line.copyBack, typed,
        this.#openedPlace(), "x act")}${replace !== null ? html`<button type="button" class="x act" data-action="replace"
        @click=${() => void this.#replaceDialog(replace.section, replace.id, ctx, this.#openedPlace())}>Replace</button>`
      : toggle !== null ? html`<button type="button" class="x" data-action=${toggle.label === "Turn on" ? "turn-on" : "turn-off"}
        ?disabled=${this.#busy} @click=${() => void this.#act(toggle.act, this.#openedPlace())}>${toggle.label}</button>`
        : nothing}</span>`}</div>`;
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

  // -- Add ------------------------------------------------------------------------------------------

  /** Add's first part: each file in the folder that no section lists, as a chip that opens
   * Add on it with the section picker. Nothing while the folder isn't read or lists none. */
  #unlistedChips(dir: SourceDir | null, ctx: Ctx) {
    const rows = notListed(dir, ctx.view);
    if (rows.length === 0) return nothing;
    return html`<h3>${UNLISTED}</h3><div class="chips" data-part="unlisted">${rows.map((row) => html`<button
      type="button" class="chip" data-unlisted=${row.key} @click=${() => this.#open({ piece: "add", kind: row.kind,
        name: row.name })}>${row.name}<span class="d">${kindWord(row.kind)}</span></button>`)}</div>
      <h3>${BY_NAME}</h3>`;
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
      ${this.#jobsAt(ADD_PLACE, ctx) /* noqa: MX7 -- jobs at a place */}</div>`;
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
      ${this.#jobsAt(GLOBAL_PLACE, ctx) /* noqa: MX7 -- jobs at a place */}
    </div>`;
  }

  async #globalOffDialog(global: OpenedGlobal): Promise<void> {
    if (global.turnOff === null) return;
    await confirmRun({ title: global.turnOff.confirm, lines: [global.turnOff.note], label: "Turn off" }, async () => {
      await this.#act(globalOffAct(freshJob()), GLOBAL_PLACE);
      return true;
    });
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
  /** Each skill's loads over the last 30 days, or null while they aren't known. */
  uses: Uses | null;
}

if (!customElements.get(TAG)) customElements.define(TAG, LoadoutPage);
