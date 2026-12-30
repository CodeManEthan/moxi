/*! Bundled with d3-hierarchy, under the ISC licence:
 *
 * d3-hierarchy 3.1.2: Copyright 2010-2021 Mike Bostock
 *
 * Permission to use, copy, modify, and/or distribute this software for any purpose
 * with or without fee is hereby granted, provided that the above copyright notice and
 * this permission notice appear in all copies.
 *
 * THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES WITH REGARD TO
 * THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS. IN NO
 * EVENT SHALL THE AUTHOR BE LIABLE FOR ANY SPECIAL, DIRECT, INDIRECT, OR CONSEQUENTIAL
 * DAMAGES OR ANY DAMAGES WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS, WHETHER
 * IN AN ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION, ARISING OUT OF OR IN
 * CONNECTION WITH THE USE OR PERFORMANCE OF THIS SOFTWARE.
 */

// <moxi-usage-page route="...">: usage's page, a ledger of tabs. Its frame, top to bottom:
//
//   div[data-part=band]         one line while something is wrong: what went wrong with
//                               the index, with `Read again`, else the plan window that
//                               fills before it resets, with `See the pace` off Overview
//   moxi-ui-tabs                the kit's strip: Overview, Windows, Sessions, Projects (or
//                               Folders), Prices, then one closable tab per open session,
//                               `+ Open…`, and at the right end the leading window's meter
//                               on every tab but Overview, in no state's tone
//   div[data-part=view]         the open tab's view (data-tab names it)
//   div[data-part=lines]        the reads that failed, one failure notice a cause
//                               (moxi-ui-notice[data-notice]), then dim lines: what the
//                               figures leave out
//   div[data-part=status]       when the sessions were last read and the files held, the
//                               act that reads new ones, what the costs are, the keys
//
// The views: Overview holds the leading window's head and, under it, what needs a look,
// what the rest of the window buys and the history (`overview.ts`); Windows the window's
// periods (`windows.ts`); Sessions the filters and the list (`sessions-tab.ts`); Projects
// (or Folders) and Prices are drawn by `projects.ts` and `prices.ts`; a session's tab
// holds that session, and Compare two side by side. Each of those files says its own
// markup. Overview, Windows, Sessions and Projects are drawn with the kit (`kitStyles`):
// their parts in boxes, their tables in its table look. The pieces this file draws keep their own:
//
//   section[data-group=limits]   one per harness with a window to draw, a row per window;
//                                a row that opens is a link, and the opened one has its
//                                lines under it (div[data-part=opened])
//   section[data-group=cost]     today, 7 days and 30 days, each with the period before
//   div[data-part=nothing]      in place of every view but Overview's while nothing is
//                               counted
//   section[data-group=chart]    Overview's daily chart: one bar a day, stacked by token
//                                class, model or project, and its own table
//   section[data-group=heat]     the Windows tab's heat map, a day a button
//   section[data-group=kinds]    the input read from cache and the dearest classes, and
//                                opened the four classes and what caching saved
//   div[data-part=session-tab]   a session's tab: its head and acts, cache's word on it,
//                                its chart, what the cost went to, its subagents' map and
//                                rows, the opened one with its requests under it
//   div[data-part=compare]       Compare: both sessions on one scale
//
// The leading window (`leading` in frame-model.ts) is the main plan window of the harness
// read most recently: its 7-day window when it is fresh, else its 5-hour. The meter shows
// it; with no fresh main window there is no meter.
//
// Keys, none of them while a field has the focus: 1 to 5 open the fixed tabs, `/` opens
// `+ Open…`, `w` closes the session tab that is open.
//
// With launcher installed the page also reads launcher's `/api/running` when it opens and
// when the tab is shown again, and at the desk follows its topic `running`
// (`launched-model.ts`). A session a running launch holds takes the launch's name where
// none was typed, `slot 4` or `terminal` before its where, and on its opened `Session`
// line the effort it was launched with. Without launcher, or while its read fails, none
// of these is drawn and the page reads as it does without them.
//
// The view places what its models return and words nothing itself: a piece whose fact
// no read carries is not in the model and is not drawn. The range and the filters are
// one state (`filter-model.ts`), held for the document's life; every read under the
// filter line is asked with it.
//
// The address names the open tab and the piece open in it (`address-model.ts`). The page
// is placed with the route the address gave. When the person moves to another tab, or
// opens a subagent in a session's tab, the page adds a history entry at its address, so
// Back returns to the view that was open before; the page itself is not placed again
// until Back or Forward places it. A plan window's working, Models and Kinds add no
// entry: opening or closing one rewrites the entry it is on. A reload or a new placement
// opens what the address names. The open session tabs are held for the document's life,
// as the filters are; an address that names a session opens its tab.
//
// `project/<key>`, the address the Projects page links to, opens Sessions over the last
// 30 days with the Project filter set to that key. The page first asks `/api/projects`
// over all time whether usage holds anything under the key; once it answers, the filter
// is set and the address becomes Sessions'. A key usage holds nothing under, and any key
// where projects is not installed (the filter is by folder there), sets the filter to
// `all` and is an address the page does not have: its line at the foot. A check that
// fails sets the filter to the key all the same, since the key may be one usage could not
// say. `compare/...` opens both sessions' tabs, the first one open.

import { css, html, LitElement, nothing, svg } from "lit";
import { keyed } from "lit/directives/keyed.js";
import { repeat } from "lit/directives/repeat.js";
import { api, gateway, gatewayActs, installed, kitStyles, navigate, readLater, subscribe, times } from "/m/ui/client.js";
import type { PopoverElement, TabEvent } from "/m/ui/client.js";

import {
  addressPath, addressWrite, addsHistoryEntry, FIXED_TABS, limitAddress, NOTHING_OPEN, parseAddress, sameAddress,
  sessionAddress, sessionOfTab, sessionTabKey, SESSIONS, settled, tabAddress, tabOf, UNKNOWN_ADDRESS, withoutTab, withTab,
} from "./address-model.ts";
import type { Address, SessionKey } from "./address-model.ts";
import { CHART, chartDraw, chartGroup, TABLE } from "./chart-model.ts";
import type { ChartDraw, ChartGroup, ChartModel, ChartPart, Series, Table } from "./chart-model.ts";
import { mostTo } from "./cost-model.ts";
import {
  Feed, parseIndexEvent, parseLimits, parsePrices, parseReadings, parseReport, parseRestartPoint, parseStatus,
  parseWindow, passOutcome,
} from "./feed.ts";
import type {
  AgentRow, DayRow, IndexEvent, Limits, ModelRow, Readings, OpenedWindow, Prices, ProjectRow, Report, RequestRow, RequestsTotal,
  RestartPoint, SessionRow, Status, TermsRow, TermsTotal,
} from "./feed.ts";
import {
  allTimePath, chartPath, chartTermsPath, customRange, figuresPath, filterLine, heldState, holdState, modelsPath,
  modelsSectionPath, placesPath, placesSectionPath, START, termsSectionPath, watchState,
} from "./filter-model.ts";
import type { FilterLine, Menu, MenuItem, PageState } from "./filter-model.ts";
import { HEAT_LABEL, HEAT_SIZE, heatDraw, heatModel, LESS, MORE } from "./heat-model.ts";
import { launchOf, parseLaunched, RUNNING_PATH, RUNNING_TOPIC } from "./launched-model.ts";
import type { Launched } from "./launched-model.ts";
import type { HeatModel } from "./heat-model.ts";
import {
  COPIED, COPY, costPath, FIND_MIN, FINDER_FIND, FINDER_FOOT, FINDER_FOOT_DAYS, FINDER_NONE, FINDER_TITLE, finderItems,
  finderPath, frameModel, hasBelow, headerSummary, leading, meterBeside, newestDay, passLine, READING, shouldPass, stripMeter,
  unpricedOf, unpricedPath, USAGE_TITLE,
} from "./frame-model.ts";
import type { Band, Cost, FailedReads, FootLine, Nothing, OtherRead, StatusLine, Strip, StripMeter } from "./frame-model.ts";
import type { LimitGroup, LimitRow } from "./limits-model.ts";
import { fmtCost, layerLine, overrideLine, RATE_FIELDS, rateLine, reconcileLines, searchPath, TERM_CLASSES } from "./views.ts";
import { CLOSE, TABLE as SECTION_TABLE } from "./sections-model.ts";
import { BILL, DETAILS, FIND, KINDS_LABEL, pricesLeft, kindsSection } from "./terms-model.ts";
import type { Kinds, PricesPart } from "./terms-model.ts";
import { sessionName, sessionsPath } from "./sessions-model.ts";
import { addressRoute } from "./address-model.ts";
import { SESSIONS_TAB_STYLES, SessionsTab } from "./sessions-tab.ts";
import type { TabActs, TabFacts } from "./sessions-tab.ts";
import { openedLimit, openedRow, readingKey, windowPath } from "./window-model.ts";
import {
  BARS_NAME, COPY_ID, OPEN_IN_SESSIONS, openedKeys, openedPaths, openedSession, restartLine, restartPath,
  sessionChart, WINDOW_NAME,
} from "./opened-session.ts";
import type { Item, Part, SessionChart } from "./opened-session.ts";
import {
  AGENTS_PAGE, agentPath, HIDE, MAIN, moreLine, OPEN, openedAgent, SHOW, shownCount, subagentLines,
} from "./subagents.ts";
import type { AgentLine } from "./subagents.ts";
import type { OpenedLimit } from "./window-model.ts";
import { parsePeriods } from "./feed.ts";
import type { Periods } from "./feed.ts";
import {
  basesOffered, basisShown, costFigure, curveDraw, headModel, otherLines, otherRows, paceWords, readingsPath,
} from "./overview-model.ts";
import { costFigureView, fillView, headView, OVERVIEW_STYLES, overviewState } from "./overview.ts";
import type { OverviewActs } from "./overview.ts";
import { parsePerPercent } from "./feed.ts";
import type { PerPercent } from "./feed.ts";
import { CALENDAR_STYLES } from "./calendar.ts";
import { calendarModel, calendarPath, dayClock } from "./calendar-model.ts";
import {
  buysModel, chartKey, chartProjects, dearestModel, dearestPath, EACH_DAY, historySwitches, LOCAL_DAY, perPercentPath,
  PROJECT_MARKS, pastLook, pastSession, projectReport, resetMarks, unpricedNotice,
} from "./overview-model.ts";
import type { Look, PastSession } from "./overview-model.ts";
import { runningReads } from "./sessions-tab-model.ts";
import { buysView, calendarView, dearestView, historyTop, looksView } from "./overview.ts";
import { WINDOWS_STYLES, WindowsReads, windowsView } from "./windows.ts";
import type { WindowsActs } from "./windows.ts";
import { mapSentence, periodsPath, periodsWindow } from "./windows-model.ts";
import { PROJECTS_STYLES, ProjectsTab } from "./projects.ts";
import { PRICES_STYLES, PricesTab } from "./prices.ts";
import { PRICE_FORM_STYLES, PriceForm } from "./price-form.ts";
import { fillChoices } from "./price-form-model.ts";
import { keepPresses } from "./press.ts";
import {
  agentLabels, agentsHead, ANOTHER_SESSION, cacheWord, CHART_HEAD, COMPARE_WITH, lowerBound, MAIN_ONLY, NO_REQUESTS,
  RESTART_LABEL, sessionHead, sessionsPageRoute, TAB_CHART, tabMap, WENT_TO, wentTo,
} from "./session-tab-model.ts";
import type { TabMap, WentTo } from "./session-tab-model.ts";
import {
  COMPARE_CHART, COMPARE_TAB, compareAddress, compareTab, inPair, marksSentence, ONE_SCALE, ONE_SCALE_NOTE, scaleRows,
  sharedScale, sideAgents, sideHead,
} from "./compare-model.ts";
import type { Pair, Side } from "./compare-model.ts";
import { cacheState, clockOf, CLOCKS_PATH, CLOCKS_TOPIC, parseClocks } from "./cache-model.ts";
import { endedWords } from "./marks-model.ts";
import type { Clocks } from "./cache-model.ts";

const TAG = "moxi-usage-page";

/** Whether the page offers its acts here: always at the desk, and on the gateway only
 * while the shell mounts them. */
function actsHere(): boolean {
  return !gateway() || gatewayActs();
}
/** What each of Overview's reads under its head is, where one fails. */
const OVERVIEW_READS: Record<string, string> = {
  perPercent: "What a point of the leading window cost", dearest: "The leading window's dearest sessions",
  chart: "Overview's daily chart", chartTerms: "Overview's daily chart's token classes", terms: "Overview's token kinds",
  places: "Overview's chart by project", project: "Overview's chart by project", calendar: "Overview's calendar",
};
/** The start of the name of Overview's read of a running launch's session, `<harness>/<id>`
 * after it. */
const RUNNING_READ = "running:";
const RUNNING_WHAT = "A running session";
const TICK_MS = 15_000;
/** The thin line beside a percent, in px: its length and its height. */
const METER = { width: 96, height: 9 };
/** How long a search of the model table waits for the typing to stop, in ms. */
const SEARCH_MS = 200;
/** The fewest characters a search of the model table takes. */
const SEARCH_MIN = 2;
/** The two line fills a stacked bar's fifth and sixth parts are drawn in, series 5 and 6
 * at two angles, set in each svg that draws them. */
const SEG_LINES = svg`<defs>
  <pattern id="seg-lines-a" width="4" height="4" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
    <path d="M1 0V4"></path></pattern>
  <pattern id="seg-lines-b" width="4" height="4" patternUnits="userSpaceOnUse" patternTransform="rotate(135)">
    <path d="M1 0V4"></path></pattern></defs>`;

// When this document last asked for a pass as a page opened, in epoch seconds.
let askedAt = 0;
// The open session tabs, held for the document's life, and each one's label and hover
// once a read has named it.
let openTabs: SessionKey[] = [];
const tabNames = new Map<string, { label: string; title: string | null }>();
// The two sessions Compare holds, for the document's life; null while it is closed.
let comparePair: Pair | null = null;
// The read of a window that was refused and so closed its row, kept for its line at the
// foot until another piece opens. It outlives one placement: the shell may place the page
// again just after the row closed and the address was rewritten.
let refusedWindow: Feed<OpenedWindow> | null = null;

/** The width of the column Overview's history and the views drawn as rows keep to, and of
 * a group's label column in it, px. */
const COLUMN_PX = 680;
const LABEL_PX = 144;
/** The width of Compare's `On one scale` column, px. */
const SCALE_PX = 320;

const STYLES = css`
  :host { display: block; max-width: var(--moxi-page-width); min-width: 0; margin: 0 auto; padding: 0 0 16px;
          color: var(--moxi-text); font-family: var(--moxi-font-sans); }
  .band { display: flex; align-items: baseline; gap: 12px; margin: 0 0 12px; padding: 8px 12px;
          border: 1px solid var(--moxi-border-strong); border-radius: var(--moxi-radius); background: var(--moxi-bg-raised);
          font-size: 14px; line-height: 20px; }
  .band .icon { color: var(--moxi-text-dim); }
  .band[data-kind=index] .icon { color: var(--moxi-state-failed); }
  .band .grow { flex: 1; min-width: 0; }
  .band b { font-weight: 600; }
  .band button, .status button, .tabs-act { flex: none; padding: 0; border: 0; background: none; font: inherit;
                                            color: var(--moxi-accent); cursor: pointer; }
  moxi-ui-tabs { margin: 0 0 14px; }
  .tabs-act { padding: 0 10px; font-size: 14px; line-height: 20px; }
  .rider { display: flex; align-items: center; gap: 8px; padding-left: 12px; font-size: var(--moxi-font-size-sm);
           line-height: 18px; color: var(--moxi-text-dim); white-space: nowrap; }
  .rider b { font-weight: 600; color: var(--moxi-text); }
  /* On a page too narrow for the meter beside the tabs, it takes a line under the strip. */
  .meterline { display: flex; margin: -6px 0 12px; }
  .meterline .rider { flex-wrap: wrap; row-gap: 2px; padding-left: 2px; }
  .mark { margin-left: 4px; color: var(--moxi-text); }
  .view { min-width: 0; }
  .old { max-width: ${COLUMN_PX}px; }
  .status { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 18px; margin-top: 18px; padding: 10px 2px 0;
            border-top: 1px solid var(--moxi-border); font-size: var(--moxi-font-size-sm); line-height: 18px;
            color: var(--moxi-text-dim); }
  .status .grow { flex: 1; }
  .finder { display: block; padding: 12px 14px; font-size: 14px; line-height: 20px; }
  .finder h3 { margin: 0 0 8px; font-size: 14px; font-weight: 600; }
  .finder input { box-sizing: border-box; width: 100%; margin: 0 0 6px; padding: 4px 8px; font: inherit;
                  color: var(--moxi-text); background: var(--moxi-bg); border: 1px solid var(--moxi-border-strong);
                  border-radius: var(--moxi-radius); }
  .finder ul { margin: 0; padding: 0; list-style: none; }
  .finder li button { display: flex; justify-content: space-between; gap: 12px; width: 100%; padding: 5px 4px; border: 0;
                      background: none; font: inherit; color: var(--moxi-text); text-align: left; cursor: pointer; }
  .finder li button:hover { background: var(--moxi-bg-hover); }
  .finder li .nm { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .finder li .d, .finder .foot { color: var(--moxi-text-dim); }
  .finder .foot { margin: 6px 0 0; font-size: var(--moxi-font-size-sm); line-height: 18px; }
  * { box-sizing: border-box; }
  /* A field or a select takes the theme's colours, not the browser's; a check box takes
     the accent, as an act. A part's own rule for one wins over these. */
  :where(select, input:not([type=checkbox], [type=radio])) {
    font: inherit; color: var(--moxi-text); background-color: var(--moxi-bg);
    border: 1px solid var(--moxi-border-strong); border-radius: var(--moxi-radius); }
  :where(input[type=checkbox], input[type=radio]) { accent-color: var(--moxi-accent); }
  p { margin: 0; }
  a, button.act { color: var(--moxi-text); text-decoration: none; cursor: pointer; }
  button.act { padding: 0; border: 0; background: none; font: inherit; }
  :focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: 2px; }
  .dim { color: var(--moxi-text-dim); }
  .reading { padding: 16px 2px 0; font-size: 14px; line-height: 20px; }
  .warnline { padding: 0 2px 14px; font-size: 14px; line-height: 20px; color: var(--moxi-text-dim);
              white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .warnline b { font-weight: 600; color: var(--moxi-text); }
  .sep { margin: 0 8px; }
  .grps { margin-top: 16px; border-top: 1px solid var(--moxi-border); }
  .grp { display: grid; grid-template-columns: ${LABEL_PX}px 1fr; padding: 5px 2px;
         border-bottom: 1px solid var(--moxi-border); }
  .gk { padding: 7px 8px 0 0; font-size: 14px; line-height: 20px; color: var(--moxi-text-dim); text-wrap: balance; }
  .gk small { display: block; font-size: 12px; line-height: 16px; font-variant-numeric: tabular-nums; }
  .gl { min-width: 0; }
  /* On Overview and Windows each group is a section: its name a heading over one raised
     box. */
  .view:is([data-tab=overview], [data-tab=windows]) .grps { margin-top: 0; border-top: 0; }
  .view:is([data-tab=overview], [data-tab=windows]) .grp { display: block; margin: 0 0 24px; padding: 0; border-bottom: 0; }
  .view:is([data-tab=overview], [data-tab=windows]) .grp > .gk { padding: 0; margin: 0 0 12px; font-size: 15px;
      font-weight: 600; line-height: 20px; color: var(--moxi-text); }
  .view:is([data-tab=overview], [data-tab=windows]) .grp > .gl { padding: 16px; border: 1px solid var(--moxi-border-strong);
      border-radius: var(--moxi-radius-lg); background: var(--moxi-bg-raised); }
  /* Token kinds' line wraps rather than cut its words, its count kept at the line's end. */
  [data-group=kinds] .one { gap: 4px 18px; }
  [data-group=kinds] .one > span:first-child { padding-right: 0; white-space: normal; overflow: visible; }
  .lim { display: grid; grid-template-columns: 96px 112px 84px 1fr; align-items: baseline; padding: 7px 0;
         font-size: 14px; line-height: 20px; white-space: nowrap; }
  .lim.reset { display: block; color: var(--moxi-text-dim); font-variant-numeric: tabular-nums; }
  .lim .u { font-variant-numeric: tabular-nums; }
  .lim .w { display: flex; justify-content: space-between; min-width: 0; color: var(--moxi-text-dim);
            font-variant-numeric: tabular-nums; }
  .lim .w b { font-weight: 400; color: var(--moxi-text); }
  a.lim { cursor: pointer; }
  .lim.open { padding-bottom: 3px; }
  .lim .w .x { font-size: var(--moxi-font-size-sm); }
  .det { margin: 4px 0 8px; padding: 8px 0 0; border-top: 1px solid var(--moxi-border);
         font-size: var(--moxi-font-size-sm); line-height: 18px; overflow-wrap: anywhere; }
  .det .r { display: grid; grid-template-columns: 76px 1fr auto; padding: 3px 0; align-items: baseline; }
  .det .k, .det .d { color: var(--moxi-text-dim); }
  .det .f { min-width: 0; }
  .det p { padding: 3px 0; }
  .det .ul { display: flex; justify-content: space-between; gap: 18px; padding: 0 0 3px;
             font-variant-numeric: tabular-nums; }
  .det .ul > :last-child { flex: none; white-space: nowrap; }
  .det .ul .n { color: var(--moxi-text); }
  .m { display: block; align-self: center; width: 96px; height: 9px; }
  .m .base { fill: var(--moxi-border-strong); }
  .m .fill { fill: var(--moxi-text); }
  .m .tick { fill: var(--moxi-text-dim); }
  .one { display: flex; justify-content: space-between; align-items: baseline; min-width: 0; padding: 7px 0;
         font-size: 14px; line-height: 20px; }
  .one > span:first-child { min-width: 0; padding-right: 18px; white-space: nowrap; overflow: hidden;
                            text-overflow: ellipsis; }
  .one .t { color: var(--moxi-text-dim); white-space: nowrap; font-variant-numeric: tabular-nums; }
  .one .pk { display: inline-block; width: 64px; color: var(--moxi-text-dim); }
  [title] { cursor: help; }
  .one2 { display: block; margin: -6px 0 0; padding-bottom: 7px; font-size: var(--moxi-font-size-sm);
          line-height: 18px; color: var(--moxi-text-dim); white-space: nowrap; overflow: hidden;
          text-overflow: ellipsis; }
  .one2.ind { padding-left: 64px; }
  .capl { display: flex; justify-content: space-between; padding: 3px 0 7px; font-size: var(--moxi-font-size-sm);
          line-height: 18px; color: var(--moxi-text-dim); }
  .note { display: flex; justify-content: space-between; padding: 12px 2px 0; font-size: var(--moxi-font-size-sm);
          line-height: 18px; color: var(--moxi-text-dim); }
  .lines { padding: 6px 2px 0; font-size: var(--moxi-font-size-sm); line-height: 18px; color: var(--moxi-text-dim);
           overflow-wrap: anywhere; }
  .lines p + p { margin-top: 2px; }
  .lines moxi-ui-notice { margin-bottom: var(--moxi-space-2); }
  .filt { position: relative; display: flex; justify-content: space-between; margin: 14px 0 12px; padding: 0 2px;
          font-size: 14px; line-height: 20px; color: var(--moxi-text-dim); white-space: nowrap; }
  .filt .fl { display: flex; flex-wrap: wrap; row-gap: 4px; min-width: 0; }
  .filt .k { margin-right: 8px; }
  .filt .sep { margin: 0 12px; }
  .filt button { padding: 0; border: 0; background: none; font: inherit; color: inherit; cursor: pointer; }
  .filt button.set, .filt .tog button[aria-pressed="true"] { color: var(--moxi-text); }
  .filt .v { position: relative; top: 1px; margin-left: 6px; font-size: 15px; line-height: 0; color: var(--moxi-text-dim); }
  .filt .tog button { margin-left: 14px; }
  .filt .tog button:disabled { color: var(--moxi-text-dim); cursor: default; }
  .filt .togs { display: flex; flex-wrap: wrap; justify-content: flex-end; row-gap: 4px; }
  .filt .tog + .tog { margin-left: 10px; }
  .anchor { position: relative; display: inline-block; }
  .menu { position: absolute; z-index: 2; left: 0; top: calc(100% + 8px); width: max-content; min-width: 240px;
          max-width: 400px;
          padding: 6px 0; border: 1px solid var(--moxi-border-strong); border-radius: 10px; background: var(--moxi-bg);
          font-size: 14px; line-height: 1.5; color: var(--moxi-text); text-align: left; white-space: normal; }
  .menu hr { margin: 6px 0; border: 0; border-top: 1px solid var(--moxi-border); }
  .menu button.it { display: grid; grid-template-columns: 20px 1fr auto; column-gap: 0; align-items: baseline; width: 100%;
                    padding: 7px 14px; color: var(--moxi-text); text-align: left; overflow-wrap: anywhere; }
  .menu button.it:hover { background: var(--moxi-bg-hover); }
  .menu .t { padding-left: 16px; color: var(--moxi-text-dim); font-variant-numeric: tabular-nums; white-space: nowrap; }
  .menu .custom { display: flex; flex-wrap: wrap; gap: 6px 8px; align-items: center; padding: 2px 14px 8px 34px;
                  color: var(--moxi-text-dim); }
  .menu .custom input { max-width: 100%; padding: 2px 4px; border: 1px solid var(--moxi-border-strong);
                        border-radius: var(--moxi-radius); background: var(--moxi-bg); color: var(--moxi-text);
                        font: inherit; font-size: var(--moxi-font-size-sm); }
  .menu .custom button { color: var(--moxi-text); }
  .grps.below { margin-top: 0; transition: opacity 180ms ease; }
  .grps.below.stale { opacity: 0.6; }
  .chartl { display: flex; justify-content: space-between; gap: 18px; padding: 7px 0 2px;
            font-size: var(--moxi-font-size-sm); line-height: 18px; color: var(--moxi-text-dim); }
  .chartl button.act { flex: none; color: inherit; }
  .none { padding: 7px 0; font-size: 14px; line-height: 20px; color: var(--moxi-text-dim); }
  svg.ch { display: block; margin: 8px 0 6px; overflow: visible; }
  svg.ch text { fill: var(--moxi-text-dim); font-size: 11px; font-family: var(--moxi-font-sans);
                font-variant-numeric: tabular-nums; }
  svg.ch text.v { fill: var(--moxi-text); }
  svg.ch .bar { fill: var(--moxi-text); fill-opacity: 0.36; }
  svg.ch .bar.now { fill-opacity: 1; }
  /* A stacked bar's parts: the theme's series colours 1 to 4, then lines of series 5 and
     6 at two angles (the plain theme's series 4 to 6 are near one grey, and the angle
     tells them apart), then the border's shade. */
  svg .seg.s1 { fill: var(--moxi-series-1); } svg .seg.s2 { fill: var(--moxi-series-2); }
  svg .seg.s3 { fill: var(--moxi-series-3); } svg .seg.s4 { fill: var(--moxi-series-4); }
  svg .seg.s5 { fill: url(#seg-lines-a); } svg .seg.s6 { fill: url(#seg-lines-b); }
  svg .seg.s7 { fill: var(--moxi-border-strong); }
  svg pattern path { stroke-width: 1.5; }
  svg #seg-lines-a path { stroke: var(--moxi-series-5); } svg #seg-lines-b path { stroke: var(--moxi-series-6); }
  /* The heat map's five steps: the text colour from faint to full; an unused day uses
     the quiet track. */
  svg .hc { fill: var(--moxi-text); }
  svg .hc.h0 { fill: var(--moxi-track); fill-opacity: 1; }
  svg .hc.h1 { fill-opacity: 0.26; } svg .hc.h2 { fill-opacity: 0.42; } svg .hc.h3 { fill-opacity: 0.58; }
  svg .hc.h4 { fill-opacity: 0.78; } svg .hc.h5 { fill-opacity: 1; }
  svg.ch.hm { margin: 6px 0 2px; }
  svg.ch.hm rect[role=button] { cursor: pointer; }
  .scroll.heat { padding: 0; }
  .scale { display: flex; align-items: center; gap: 3px; padding: 0 0 8px; font-size: var(--moxi-font-size-sm);
           line-height: 18px; color: var(--moxi-text-dim); }
  .scale svg:first-of-type { margin-left: 3px; } .scale svg:last-of-type { margin-right: 3px; }
  .chartn { padding: 10px 0 0; font-size: var(--moxi-font-size-sm); line-height: 18px; color: var(--moxi-text); }
  .charth { display: flex; justify-content: space-between; align-items: baseline; gap: 18px; padding: 10px 0 0;
            font-size: var(--moxi-font-size-sm); line-height: 18px; color: var(--moxi-text-dim); }
  .charth .chartn { padding: 0; }
  .charth button.act { flex: none; color: inherit; }
  .chartc { padding: 0 0 4px; font-size: var(--moxi-font-size-sm); line-height: 18px; color: var(--moxi-text-dim); }
  .legend { display: flex; flex-wrap: wrap; gap: 2px 16px; margin: 0; padding: 0 0 6px; list-style: none;
            font-size: var(--moxi-font-size-sm); line-height: 18px; color: var(--moxi-text-dim); }
  .legend svg { display: inline-block; margin-right: 6px; vertical-align: -1px; }
  svg.ch .ax { stroke: var(--moxi-border-strong); stroke-width: 1; }
  svg.ch .gr { stroke: var(--moxi-track); stroke-width: 1; }
  svg.ch .dash { fill: none; stroke: var(--moxi-text-dim); stroke-width: 1; stroke-dasharray: 3 3; }
  svg.ch .hit { fill: none; pointer-events: all; }
  svg.ch .ln { fill: none; stroke: var(--moxi-text); stroke-width: 1.5; stroke-linejoin: round; }
  /* The dots' edges take the colour of the box the chart stands in. */
  svg.ch .dot { fill: var(--moxi-text); stroke: var(--moxi-bg-raised); stroke-width: 2; }
  svg.ch .mk { stroke: var(--moxi-text-faint); stroke-width: 1; stroke-dasharray: 2 3; }
  svg.ch .mk.strong { stroke: var(--moxi-text); }
  svg.ch .cross { fill: var(--moxi-text-dim); stroke: var(--moxi-bg-raised); stroke-width: 2; }
  svg.ch .cross.strong { fill: var(--moxi-text); }
  svg.ch text.strong { fill: var(--moxi-text); }
  svg.ch.ses-ch { max-width: 100%; height: auto; margin: 0; }
  svg.ch.map { max-width: 100%; height: auto; margin: 4px 0 6px; }
  svg.ch.map .cell { fill: var(--moxi-text); fill-opacity: 0.1; }
  svg.ch.map .cell.on { fill-opacity: 0.3; }
  .det .x { padding-left: 18px; color: var(--moxi-text-dim); }
  .det .x.act { color: var(--moxi-text); }
  .ses .det { margin: 9px 0 3px; }
  .det .cw { padding: 4px 0 2px; }
  .det .foot { display: flex; flex-wrap: wrap; gap: 4px 18px; padding: 9px 0 0 76px; }
  .det .under { padding-top: 6px; }
  .scroll { max-width: 100%; overflow-x: auto; padding: 2px 0 6px; }
  /* Where a table is wider than its box, the box scrolls and no cell breaks its words. */
  .scroll > .moxi-table :is(th, td) { white-space: nowrap; }
  .quietline { padding: 150px 0 14px; font-size: 22px; line-height: 32px; text-align: center;
               letter-spacing: -0.005em; }
  .grp.is-open .gk { color: var(--moxi-text); }
  .rows { padding: 2px 0 6px; }
  .tr2 { display: grid; grid-template-columns: minmax(0, 1fr) 150px minmax(64px, auto); padding: 5px 0;
         font-size: 14px; line-height: 20px; white-space: nowrap; }
  .tr2 + .tr2 { border-top: 1px solid var(--moxi-border); }
  .tr2 .nm { min-width: 0; overflow: hidden; text-overflow: ellipsis; }
  .tr2 .d { color: var(--moxi-text-dim); }
  .tr2 .n { text-align: right; font-variant-numeric: tabular-nums; }
  .rows p { max-width: 520px; padding: 4px 0 6px; font-size: var(--moxi-font-size-sm); line-height: 18px;
            color: var(--moxi-text-dim); overflow-wrap: anywhere; }
  .rows p a { color: var(--moxi-text); }
  .rows p.acts { padding-top: 0; }
  .rows .act { color: var(--moxi-text-dim); }
  .acts .act + .act { margin-left: 18px; }
  .one .d { color: var(--moxi-text-dim); }
  .sub1 { padding: 7px 0 0; font-size: var(--moxi-font-size-sm); line-height: 18px; color: var(--moxi-text-dim); }
  .ses { min-width: 0; }
  .ses .do { font-size: var(--moxi-font-size-sm); line-height: 18px; color: var(--moxi-text-dim); }
  .more { display: flex; justify-content: space-between; gap: 18px; margin-top: 5px; padding: 9px 0 8px;
          border-top: 1px solid var(--moxi-border); font-size: var(--moxi-font-size-sm); line-height: 18px;
          color: var(--moxi-text-dim); }
  .more .act { flex: none; color: var(--moxi-text); }
  .more + .more { margin-top: 0; padding-top: 0; border-top: 0; }
  .tr2.p5 { grid-template-columns: minmax(0, 1fr) 74px 74px 86px 82px; font-size: var(--moxi-font-size-sm); }
  .tr2.th { color: var(--moxi-text-dim); align-items: end; }
  .tr2.th span { white-space: normal; }
  .moxi-table .d { color: var(--moxi-text-dim); }
  /* A cost that is not whole: a dim mark after it, its reason on hover and, for a screen
     reader, in the cell's text. The hidden text is placed against the mark, so in a table
     that scrolls in its box it stays in the box and never widens the page. */
  .nw { position: relative; margin-left: 2px; color: var(--moxi-text-dim); cursor: help; }
  .vh { position: absolute; width: 1px; height: 1px; margin: -1px; padding: 0; overflow: hidden;
        clip-path: inset(50%); white-space: nowrap; border: 0; }
  .scroll > .moxi-table td.wrap { min-width: 8em; white-space: normal; overflow-wrap: anywhere; }
  .moxi-table tr[data-line="subtotal"] td, .moxi-table tr[data-line="total"] td { font-weight: 600; }
  /* The bill and the rates keep every column and scroll inside their box; the Model column
     stays in view, on the colour it stands on, over the cells that scroll under it. */
  .moxi-table.bill :is(th, td):first-child { position: sticky; left: 0; z-index: 1; padding-right: 12px; }
  .moxi-table.bill td:first-child { background: var(--moxi-bg-raised); }
  .moxi-table.bill tbody tr:hover td:first-child { background: var(--moxi-bg-hover); }
  /* What an act opens stands under it: its table in a box, its words outside it. */
  .under { padding: 12px 0 6px; }
  .under > p { margin: 8px 0 0; font-size: var(--moxi-font-size-sm); line-height: 18px; color: var(--moxi-text-dim); }
  .under .sub { color: var(--moxi-text); padding-bottom: 0; }
  .under ul { margin: 0; padding: 0 0 6px 18px; font-size: var(--moxi-font-size-sm); line-height: 18px;
              color: var(--moxi-text-dim); overflow-wrap: anywhere; }
  .find { display: flex; gap: 8px; align-items: center; padding: 0 0 4px; font-size: var(--moxi-font-size-sm);
          color: var(--moxi-text-dim); }
  .find input { box-sizing: border-box; height: 36px; min-width: 0; flex: 1; max-width: 260px; padding: 0 8px; font: inherit;
                color: var(--moxi-text); border: 1px solid var(--moxi-border-strong); border-radius: var(--moxi-radius);
                background: var(--moxi-bg-raised); }
  .find + .moxi-box { margin-top: 8px; }
  .grps + .nothing .quietline { padding-top: 56px; }
  .first { font-size: 14px; line-height: 1.6; color: var(--moxi-text-dim); text-align: center; }
  .first p { max-width: 520px; margin: 0 auto; }
  .first p + p { margin-top: 14px; }
  .first .x { border-bottom: 1px solid var(--moxi-border); }
  .first code { font-family: var(--moxi-font-mono); font-size: var(--moxi-font-size-sm); color: var(--moxi-text);
                margin-right: 12px; }
  /* A session's own tab, and Compare. */
  .onetab, .cmp { font-size: 14px; line-height: 20px; }
  .shead { display: flex; justify-content: space-between; align-items: flex-start; gap: 18px; margin: 0 0 14px; }
  .shead h2 { margin: 0; font-size: var(--moxi-font-size-lg); line-height: 28px; font-weight: 600; overflow-wrap: anywhere; }
  .shead .meta, .cmp .meta { color: var(--moxi-text-dim); font-size: var(--moxi-font-size-sm); line-height: 18px; }
  .shead .right { flex: none; text-align: right; }
  .shead .cost { font-size: var(--moxi-font-size-lg); line-height: 28px; font-weight: 600; font-variant-numeric: tabular-nums; }
  .sacts { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 8px; margin-top: 6px; }
  .sbody { display: grid; grid-template-columns: minmax(0, 1fr) 380px; gap: 32px; align-items: start; }
  .sbody .moxi-section, .cmp .moxi-section { margin: 0; }
  .sbody > div > .moxi-section + .moxi-section, .sbody > div > .moxi-section + .sline { margin-top: 24px; }
  /* A box that holds more than a table has room inside its edge. */
  .sbox { padding: 16px; }
  .snote { margin: 2px 0 0; font-size: var(--moxi-font-size-sm); line-height: 18px; color: var(--moxi-text-dim); }
  .snote b { font-weight: 400; color: var(--moxi-text); }
  .sline { margin: 10px 0 0; padding: 8px 12px; border: 1px solid var(--moxi-border); border-radius: var(--moxi-radius);
           background: var(--moxi-bg-sunken); font-size: var(--moxi-font-size-sm); line-height: 18px;
           color: var(--moxi-text-dim); }
  .sline moxi-ui-icon { margin-right: 6px; color: var(--moxi-text); vertical-align: -3px; }
  .went svg { display: block; width: 100%; height: 12px; margin: 0 0 8px; }
  .went .seg1 { fill: var(--moxi-series-1); } .went .seg2 { fill: var(--moxi-series-2); }
  .went .seg3 { fill: var(--moxi-series-3); } .went .seg4 { fill: var(--moxi-series-4); }
  .went ul { margin: 0; padding: 0; list-style: none; font-size: var(--moxi-font-size-sm); line-height: 20px; }
  .went li { display: grid; grid-template-columns: 16px 1fr auto; align-items: center; }
  .went li svg { width: 10px; height: 10px; margin: 0; }
  .went li .n { font-variant-numeric: tabular-nums; }
  svg.ch.map g[role=button] { cursor: pointer; }
  svg.ch.map .cell.main { fill-opacity: 0.2; }
  .sfoot { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 24px; }
  .sagent { margin: 24px 0 0; }
  /* The opened subagent's box is its edge: no rule of its own over it. */
  .sagent .det { margin: 0; padding: 0; border-top: 0; }
  .onetab .moxi-box > .scroll { padding: 0; border-radius: calc(var(--moxi-radius-lg) - 1px); }
  .cmp { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr) ${SCALE_PX}px; gap: 28px; align-items: start; }
  .cmp .moxi-section-head h2 { font-size: 16px; line-height: 24px; }
  .cmp h2 button { padding: 0; border: 0; background: none; font: inherit; color: var(--moxi-text); text-align: left;
                   cursor: pointer; overflow-wrap: anywhere; }
  .cmp h2 button:hover { text-decoration: underline; }
  .cmp aside .moxi-note { margin: -4px 0 8px; line-height: 18px; }
  .cmp aside .moxi-box + p { margin: 8px 0 0; font-size: var(--moxi-font-size-sm); line-height: 18px; color: var(--moxi-text-dim); }
  .cmp .moxi-box > .scroll { padding: 0; border-radius: calc(var(--moxi-radius-lg) - 1px); }
  .cmp .sagents { margin: 8px 0 0; font-size: var(--moxi-font-size-sm); line-height: 18px; color: var(--moxi-text-dim); }
  /* A session's name over a column keeps its letters as written, and wraps. */
  .cmp .moxi-table thead th { text-transform: none; letter-spacing: normal; white-space: normal; }
  /* A row's name is a header cell the kit draws as a column's label: here it is drawn as a
     cell, in the text colour. */
  .cmp .moxi-table tbody th { height: var(--moxi-row-height); padding: var(--moxi-space-2) var(--moxi-space-3);
                              border-bottom: 1px solid var(--moxi-border); color: var(--moxi-text);
                              font-size: inherit; font-weight: 400; text-transform: none; letter-spacing: normal; }
  .cmp .moxi-table tbody tr:last-child th { border-bottom: 0; }
  .cmp .moxi-table td.larger { font-weight: 600; }
  .pick { display: block; padding: 12px 14px; font-size: 14px; line-height: 20px; }
  .pick h3 { margin: 0 0 8px; font-size: 14px; font-weight: 600; }
  .pick ul { margin: 0; padding: 0; list-style: none; }
  .pick li button { display: block; width: 100%; padding: 5px 4px; border: 0; background: none; font: inherit;
                    color: var(--moxi-text); text-align: left; cursor: pointer; overflow-wrap: anywhere; }
  .pick li button:hover { background: var(--moxi-bg-hover); }
  @media (max-width: 960px) {
    .sbody { grid-template-columns: minmax(0, 1fr); }
    .cmp { grid-template-columns: minmax(0, 1fr); }
  }
  @media (max-width: 720px) {
    :host { padding-top: 10px; }
    .warnline { white-space: normal; }
    .grp { display: block; padding: 4px 0 6px; }
    .gk { padding-top: 9px; font-size: var(--moxi-font-size-sm); }
    .gk small { display: inline; margin-left: 8px; }
    .lim { grid-template-columns: 96px 1fr 96px; row-gap: 0; }
    .lim .m { grid-column: 3; grid-row: 1; }
    .lim .u { grid-column: 2; grid-row: 1; }
    .lim .w { grid-column: 1 / 4; font-size: var(--moxi-font-size-sm); line-height: 18px; white-space: normal; }
    .lim.reset { white-space: normal; }
    .one { display: block; }
    .one > span:first-child { display: block; padding-right: 0; white-space: normal; }
    .one .t { display: block; padding-left: 64px; font-size: var(--moxi-font-size-sm); line-height: 18px; }
    [data-group=kinds] .one .t { padding-left: 0; }
    .one2 { margin-top: 0; white-space: normal; }
    .filt { flex-wrap: wrap; row-gap: 4px; }
    .filt .togs { justify-content: flex-start; }
    .filt .togs .tog:first-child button:first-child { margin-left: 0; }
    .filt .fl { column-gap: 18px; }
    .filt .fl .sep { display: none; }
    .filt .anchor { position: static; }
    .menu { max-width: calc(100% - 4px); }
    .menu button.it { grid-template-columns: 20px 1fr auto; }
    .tr2 { grid-template-columns: minmax(0, 1fr) 64px minmax(64px, auto); }
    .tr2.p5 { grid-template-columns: minmax(0, 1fr) 48px 52px 84px 52px; }
    .det .foot { padding-left: 0; }
    .det .r[data-part=agents] > .f { grid-column: 1 / -1; }
    .capl, .note { display: block; }
    .capl span, .note span { display: block; }
    .quietline { padding-top: 56px; white-space: normal; }
    .shead { flex-direction: column; gap: 8px; }
    .shead .right { text-align: left; }
    .sacts { justify-content: flex-start; }
  }
`;

export class UsagePage extends LitElement {
  static styles = [kitStyles, STYLES, CALENDAR_STYLES, OVERVIEW_STYLES, WINDOWS_STYLES, SESSIONS_TAB_STYLES, PROJECTS_STYLES, PRICES_STYLES,
                   PRICE_FORM_STYLES];

  static properties = {
    route: { type: String },
    tick: { state: true },
    copied: { state: true },
    menu: { state: true },
    custom: { state: true },
    tabled: { state: true },
    heatTable: { state: true },
    pricesPart: { state: true },
    searchText: { state: true },
    sessionPart: { state: true },
    copiedId: { state: true },
    agentsShown: { state: true },
    agentPart: { state: true },
    width: { state: true },
    finder: { state: true },
    finderText: { state: true },
    comparePick: { state: true },
  };

  route = "";
  tick = 0;
  /** The command was just copied. */
  copied = false;
  /** The filter whose menu is open. */
  menu: Menu["key"] | null = null;
  /** The Range menu shows the two days of `From … to …`. */
  custom = false;
  /** The charts whose tables stand in their place, by `ChartPart` key. Each chart goes
   * back to its chart, the heat map with them, whenever what they show is drawn again:
   * a new address, range, filter, measure or split, or a pass that read the index. */
  tabled: ReadonlySet<string> = new Set();
  /** The heat map's table stands in its place. */
  heatTable = false;
  /** What is open under the price table. */
  pricesPart: PricesPart | null = null;
  /** What `Find a model` searches for. */
  searchText = "";
  /** What is open under the opened session's lines: its table or its bill. */
  sessionPart: "table" | "bill" | null = null;
  /** The opened session's id was just copied. */
  copiedId = false;
  /** How many of the opened session's subagents `Show` has asked for; none until it is
   * pressed. */
  agentsShown = 0;
  /** What is open under the opened subagent's lines: its table. */
  agentPart: "table" | null = null;
  /** The element's own width, in px. */
  width = 680;
  /** `+ Open…` is open. */
  finder = false;
  /** What `+ Open…` searches for. */
  finderText = "";
  /** `Compare with…`'s list of the other open sessions is open. */
  comparePick = false;
  /** The session `+ Open…` was opened from by `Compare with…`: the one it picks is
   * compared with it. Null for a plain `+ Open…`. */
  #compareFrom: SessionKey | null = null;
  /** Compare's reads, a session's agents and its main agent's requests for each side,
   * and the pair they were asked for. */
  #compareReads: { requests: Feed<Report<RequestRow, RequestsTotal>>; session: Feed<Report<AgentRow>> }[] | null = null;
  #compareKey: string | null = null;
  /** Cache's clock records, with cache installed, read once a session's tab or Compare
   * opens. */
  #clocks: Feed<Clocks> | null = null;

  #limits: Feed<Limits> | null = null;
  #status: Feed<Status> | null = null;
  /** The Cost rows' report. */
  #daily: Feed<Report<DayRow>> | null = null;
  #event: IndexEvent | null = null;
  /** How many `index` events have come. */
  #events = 0;
  /** What a pass the page asked for came to, when it did not start. */
  #pass: string | null = null;
  /** The Windows tab's reads, while it shows. */
  #windowsReads: WindowsReads | null = null;
  /** The reads under the filter line, opened for the state they were asked with: the
   * range's figures and the menus' lists. */
  #figures: Feed<Report<DayRow>> | null = null;
  #allTime: Feed<Report<DayRow>> | null = null;
  #places: Feed<Report<ProjectRow>> | null = null;
  #models: Feed<Report<ModelRow>> | null = null;
  /** The opened session's reads, each with the query its row was read with, and its
   * restart point. */
  #openedReads: { requests: Feed<Report<RequestRow, RequestsTotal>>; terms: Feed<Report<TermsRow, TermsTotal>>;
             session: Feed<Report<AgentRow>>; restart: Feed<RestartPoint> } | null = null;
  #openedKey: string | null = null;
  /** The canvas the chart's words are measured on; null where the page has none. */
  #measuring: CanvasRenderingContext2D | null | undefined = undefined;
  /** The opened subagent's requests, read with the session's query. */
  #agentRead: Feed<Report<RequestRow, RequestsTotal>> | null = null;
  #agentPath: string | null = null;
  /** Today's two dearest sessions under no filter, for the Cost row's `most to`. */
  #mostToday: Feed<Report<SessionRow>> | null = null;
  /** The Projects tab's reads and its own state. */
  #projects = new ProjectsTab((path) => api("usage", path), () => this.requestUpdate());
  /** The Prices tab's reads. */
  #pricesTab = new PricesTab((path) => api("usage", path), () => this.requestUpdate());
  #priceForm = new PriceForm((path, body) => api("usage", path, body), () => this.requestUpdate(),
                             () => this.#readCountedAgain());
  /** The price form has just opened, and its first box takes the focus once drawn. */
  #priceFocus = false;
  /** Launcher's running launches, with launcher installed. */
  #launched: Feed<Launched> | null = null;
  /** The models with no price over the last 30 days, for `Prices ●`. */
  #unpriced: Feed<Report<ModelRow>> | null = null;
  #unpricedPath: string | null = null;
  /** The leading window's readings and paces. */
  #readings: Feed<Readings> | null = null;
  #readingsPath: string | null = null;
  #readingsKey: string | null = null;
  /** Overview's reads: the leading window's opened answer (the session its newest
   * reading came from), its last periods, and each other window's readings. */
  #leadWindow: Feed<OpenedWindow> | null = null;
  #leadWindowPath: string | null = null;
  #periods: Feed<Periods> | null = null;
  #periodsPath: string | null = null;
  #overviewKey: string | null = null;
  #otherReadings = new Map<string, Feed<Readings>>();
  /** Overview's reads under its head, each by its name with the path it was asked with. */
  #ovReads = new Map<string, { path: string; feed: Feed<unknown> }>();
  /** `+ Open…`'s list, and the path it was read with. */
  #finderRead: Feed<Report<SessionRow>> | null = null;
  #finderPath: string | null = null;
  #cancelFinder = (): void => {};
  #mostPath: string | null = null;
  /** `Find a model`'s search, and the text it was asked with. */
  #search: Feed<Prices> | null = null;
  #searched = "";
  /** Cancels the search waiting to be sent. */
  #cancelSearch = (): void => {};
  /** What is open: the piece the address names. */
  #at: Address = NOTHING_OPEN;
  /** The opened limit row's read, with the window it reads and the reading it was last
   * asked for. */
  #window: Feed<OpenedWindow> | null = null;
  #windowPath: string | null = null;
  #windowKey: string | null = null;
  #asked: string | null = null;
  /** The state and folders the reads under the filter line were asked under. */
  #askedFilters: string | null = null;
  #askedAllTime: string | null = null;
  /** The address and state the charts were last drawn for. */
  #drawnFor: string | null = null;
  #resize: ResizeObserver | null = null;
  #stops: (() => void)[] = [];
  #timer: ReturnType<typeof setInterval> | undefined;
  #shown = (): void => {
    if (document.visibilityState !== "visible") return;
    void this.#limits?.refresh();
    void this.#status?.refresh();
    void this.#window?.refresh();
    void this.#launched?.refresh();
    void this.#clocks?.refresh();
  };

  /** The running launches as the page draws them: null without launcher, before its
   * first answer and while its last read failed. */
  #running(): Launched | null {
    const feed = this.#launched;
    if (feed === null || feed.failure !== null || feed.refused !== null || feed.gone) return null;
    return feed.value;
  }

  /** The newest day the page's answers carried, else this browser's. */
  #today(): string {
    return newestDay(this.#limits?.value?.today, this.#status?.value?.today, this.#daily?.value?.today)
      ?? times.day(Date.now() / 1000);
  }

  connectedCallback(): void {
    super.connectedCallback();
    const update = () => this.requestUpdate();
    const limits = new Feed<Limits>(() => api("usage", "api/limits"), parseLimits, update);
    const status = new Feed<Status>(() => api("usage", "api/status"), parseStatus, update);
    const daily = new Feed<Report<DayRow>>(() => api("usage", costPath(this.#today())), parseReport, update);
    this.#limits = limits;
    this.#status = status;
    this.#daily = daily;
    void limits.refresh().then(() => {
      if (this.#limits === limits) this.#stops.push(subscribe("usage", "limits", (data) => limits.topic(data)));
    });
    void status.refresh().then(() => {
      if (this.#status !== status) return;
      this.#stops.push(subscribe("usage", "index", (data) => this.#indexEvent(data)));
      const now = limits.now();
      if (shouldPass(status.value, now) && now - askedAt > 60) {
        askedAt = now;
        void this.#askPass();
      }
    });
    void daily.refresh();
    if (installed("launcher")) {
      const launched = new Feed<Launched>(() => api("launcher", RUNNING_PATH), parseLaunched, update);
      this.#launched = launched;
      void launched.refresh().then(() => {
        if (this.#launched === launched && !gateway()) {
          this.#stops.push(subscribe("launcher", RUNNING_TOPIC, (data) => launched.topic(data)));
        }
      });
    }
    this.#stops.push(watchState(update), keepPresses(this));
    this.#resize = new ResizeObserver((entries) => {
      const found = Math.floor(entries[0]?.contentRect.width ?? 0);
      if (found > 0 && found !== this.width) this.width = found;
    });
    this.#resize.observe(this);
    document.addEventListener("visibilitychange", this.#shown);
    document.addEventListener("pointerdown", this.#outside);
    window.addEventListener("keydown", this.#onKey);
    this.#timer = setInterval(() => { this.tick += 1; }, TICK_MS);
  }

  disconnectedCallback(): void {
    super.disconnectedCallback();
    for (const feed of [this.#limits, this.#status, this.#daily, this.#mostToday, this.#launched, this.#unpriced,
                        this.#readings, this.#finderRead]) feed?.close();
    this.#limits = this.#status = this.#daily = this.#mostToday = this.#launched = null;
    this.#unpriced = this.#readings = this.#finderRead = null;
    this.#mostPath = this.#unpricedPath = this.#readingsPath = this.#readingsKey = this.#finderPath = null;
    this.#cancelFinder();
    this.#closeBoard();
    this.#closeOpened();
    this.#closeCompare();
    this.#clocks?.close();
    this.#clocks = null;
    this.#projectCheck?.close();
    this.#projectCheck = null;
    this.#closeWindow();
    this.#windowsReads?.close();
    this.#windowsReads = null;
    this.#closeBelow();
    this.#closeOverview();
    this.#projects.close();
    this.#pricesTab.close();
    for (const stop of this.#stops) stop();
    this.#stops = [];
    this.#resize?.disconnect();
    this.#resize = null;
    document.removeEventListener("visibilitychange", this.#shown);
    document.removeEventListener("pointerdown", this.#outside);
    window.removeEventListener("keydown", this.#onKey);
    clearInterval(this.#timer);
  }

  /** The page's range, filters and measure: one state for every piece under the filter
   * line, held for the document's life. */
  get state(): PageState {
    return heldState();
  }

  /** Changes the range, a filter or the measure; every piece that reads under them
   * reads again. */
  setState(patch: Partial<PageState>): void {
    holdState(patch);
  }

  /** What is open: the piece the address names. */
  get address(): Address {
    return this.#at;
  }

  /** Opens a piece, closing the one that was open; `{ piece: "none" }` closes it. A move
   * to another view adds a history entry (`addsHistoryEntry`), so Back returns to the view
   * that was open; a move within one rewrites the entry the page is on. */
  open(address: Address): void {
    const next = settled(address, this.#folders());
    if (next.piece === "sessions" && next.harness !== null && next.session !== null) {
      openTabs = withTab(openTabs, { harness: next.harness, session: next.session });
    }
    if (next.piece === "compare") this.#holdPair({ a: next.a, b: next.b });
    this.finder = false;
    this.comparePick = false;
    this.#compareFrom = null;
    if (sameAddress(next, this.#at)) return;
    refusedWindow = null;
    const was = this.#at;
    const sameSession = was.piece === "sessions" && next.piece === "sessions" && was.session !== null
      && was.harness === next.harness && was.session === next.session;
    if (!sameSession) {
      this.sessionPart = null;
      this.copiedId = false;
      this.agentsShown = 0;
    }
    this.agentPart = null;
    this.#closePart();
    this.#setAt(next, { push: addsHistoryEntry(was, next) });
    this.requestUpdate();
  }

  /** Makes `address` the open piece and writes it to the browser's address: in a new
   * history entry with `push`, else in place of the entry the page is on. */
  #setAt(address: Address, { push = false }: { push?: boolean } = {}): void {
    this.#at = address;
    const path = addressWrite(address, location.pathname);
    if (path === null) return;
    if (push) history.pushState(null, "", path);
    else history.replaceState(history.state, "", path);
  }

  /** Compare holds `pair`, and both its sessions have tabs. */
  #holdPair(pair: Pair): void {
    openTabs = withTab(withTab(openTabs, pair.a), pair.b);
    comparePair = { a: { ...pair.a }, b: { ...pair.b } };
  }

  /** A tab of the strip was picked: a fixed tab opens its view, a session's tab that
   * session, Compare its two. */
  #selectTab(key: string | null): void {
    if (key === null) return;
    if (key === COMPARE_TAB) {
      if (comparePair !== null) this.open(compareAddress(comparePair));
      return;
    }
    const session = sessionOfTab(key);
    if (session !== null) {
      this.open(sessionAddress(session.harness, session.session));
      return;
    }
    const fixed = FIXED_TABS.find((tab) => tab === key);
    if (fixed !== undefined) this.open(tabAddress(fixed, this.#folders()));
  }

  /** A session's tab was closed: it leaves the strip, and when it was open the tab in
   * its place opens, else Sessions. Closing one of Compare's sessions closes Compare too.
   * Closing Compare, when it was open, opens the last session tab, else Sessions. */
  #closeTab(key: string | null): void {
    const shown = tabOf(this.#at) === key;
    const last = (): Address => {
      const tab = openTabs[openTabs.length - 1];
      return tab === undefined ? SESSIONS : sessionAddress(tab.harness, tab.session);
    };
    if (key === COMPARE_TAB) {
      comparePair = null;
      if (shown) this.open(last());
      this.requestUpdate();
      return;
    }
    const session = key === null ? null : sessionOfTab(key);
    if (session === null) return;
    const compared = inPair(comparePair, session);
    if (compared) comparePair = null;
    const { tabs, next } = withoutTab(openTabs, session);
    openTabs = tabs;
    if (shown) this.open(next === null ? SESSIONS : sessionAddress(next.harness, next.session));
    else if (compared && tabOf(this.#at) === COMPARE_TAB) this.open(last());
    this.requestUpdate();
  }

  /** The page's keys: 1 to 5 the fixed tabs, `/` opens `+ Open…`, `w` closes the
   * session's tab that is open. None while a field has the focus or with a modifier. */
  #onKey = (event: KeyboardEvent): void => {
    if (event.ctrlKey || event.metaKey || event.altKey || event.defaultPrevented) return;
    const target = event.composedPath()[0] as HTMLElement | undefined;
    if (target && (["INPUT", "SELECT", "TEXTAREA"].includes(target.tagName) || target.isContentEditable)) return;
    if (this.#frameCounted === false) return;
    const fixed = /^[1-5]$/.test(event.key) ? FIXED_TABS[Number(event.key) - 1] : undefined;
    if (fixed !== undefined) {
      event.preventDefault();
      this.open(tabAddress(fixed, this.#folders()));
    } else if (event.key === "/") {
      event.preventDefault();
      this.#openFinder();
    } else if (tabOf(this.#at) === "sessions" && ["j", "k", "x", "Enter"].includes(event.key)) {
      const state = heldState();
      const today = this.#today();
      if (this.#tab.key(event, this.#tabFacts(state, today), this.#tabActs(null))) event.preventDefault();
    } else if (event.key === "w") {
      const tab = tabOf(this.#at);
      if (sessionOfTab(tab) === null && tab !== COMPARE_TAB) return;
      event.preventDefault();
      this.#closeTab(tab);
    }
  };

  /** Whether the strip holds more than Overview: something is counted. Set as the page
   * draws. */
  #frameCounted: boolean | null = null;

  /** Opens `+ Open…`; with `compareFrom`, from `Compare with…`, hung under that button,
   * and the session it picks is compared with that one. */
  #openFinder(compareFrom: SessionKey | null = null): void {
    this.finder = true;
    this.finderText = "";
    this.comparePick = false;
    this.#compareFrom = compareFrom;
    void this.updateComplete.then(() => {
      const pop = this.renderRoot.querySelector<PopoverElement>("moxi-ui-popover.finder");
      if (pop === null) return;
      pop.anchor = this.renderRoot.querySelector(compareFrom === null ? "[data-part=open-session]"
        : "[data-act=compare-with]") ?? this.renderRoot.querySelector("[data-part=open-session]");
      pop.querySelector<HTMLInputElement>("input")?.focus();
    });
  }

  #closeFinder(): void {
    this.finder = false;
    this.#compareFrom = null;
    this.#cancelFinder();
    this.#finderRead?.close();
    this.#finderRead = null;
    this.#finderPath = null;
    void this.updateComplete.then(() =>
      this.renderRoot.querySelector<HTMLElement>("[data-part=open-session]")?.focus());
  }

  /** `+ Open…`'s list follows its search, read once the typing pauses. */
  #followFinder(today: string): void {
    if (!this.finder) return;
    const opened = leading(this.#limits?.value ?? null).lead?.opened ?? null;
    const path = finderPath(opened, today, this.finderText);
    if (path === this.#finderPath) return;
    this.#finderPath = path;
    this.#cancelFinder();
    const ask = (): void => {
      this.#finderRead?.close();
      this.#finderRead = new Feed<Report<SessionRow>>(() => api("usage", path), parseReport, () => this.requestUpdate())
        .hold(this.#finderRead?.value ?? null);
      void this.#finderRead.refresh();
    };
    if (this.#finderRead === null) ask();
    else this.#cancelFinder = readLater(ask, SEARCH_MS);
  }

  #closeWindow(): void {
    this.#window?.close();
    this.#window = null;
    this.#windowPath = this.#windowKey = null;
  }

  /** The opened limit row's read follows the address and the limits: it is asked when
   * the row opens and again when the row's reading changes. The row closes when the
   * limits no longer hold it as fresh and when its read is refused. */
  #followWindow(): void {
    const at = this.#at;
    const limits = this.#limits;
    if (at.piece !== "limit" || limits === null) {
      this.#closeWindow();
      return;
    }
    if (this.#window !== null && this.#window.refused !== null) {
      refusedWindow = this.#window;
      this.#window = null;
      this.#closeWindow();
      this.#setAt(NOTHING_OPEN);
      return;
    }
    const rows = limits.value?.rows;
    if (rows === undefined) return;
    const row = openedRow(rows, at);
    if (row === null) {
      this.#closeWindow();
      this.#setAt(NOTHING_OPEN);
      return;
    }
    const path = windowPath(at);
    const key = readingKey(row);
    if (this.#window === null || this.#windowPath !== path) {
      this.#closeWindow();
      this.#window = new Feed<OpenedWindow>(() => api("usage", path), parseWindow, () => this.requestUpdate());
      this.#windowPath = path;
      void this.#window.refresh();
    } else if (key !== this.#windowKey) {
      void this.#window.refresh();
    }
    this.#windowKey = key;
  }

  /** A press outside an open menu closes it. */
  #outside = (event: Event): void => {
    if (this.menu === null) return;
    const inside = event.composedPath().some((node) => node instanceof Element && node.classList.contains("anchor"));
    if (!inside) this.#closeMenu();
  };

  #closeMenu(): void {
    this.menu = null;
    this.custom = false;
  }

  /** Every read under the filter line that is open, each once. */
  #belowFeeds(): { close(): void; refresh(): Promise<void> }[] {
    return [this.#figures, this.#allTime, this.#places, this.#models].filter((feed) => feed !== null);
  }

  #closeBelow(): void {
    for (const feed of this.#belowFeeds()) feed.close();
    this.#figures = this.#allTime = this.#places = this.#models = null;
    this.#closeBoard();
    this.#closePart();
    this.#asked = this.#askedFilters = this.#askedAllTime = null;
  }

  /** The read that says whether usage holds anything under the key of a `project/<key>`
   * address, while it runs. */
  #projectCheck: Feed<Report<ProjectRow>> | null = null;

  /** What a `project/<key>` address opens while usage is asked about the key: Sessions,
   * or an address the page does not have where the filter is by folder. When the answer
   * comes, a key usage holds sets the Project filter and the last 30 days, and the
   * address becomes Sessions'; one it doesn't sets the filter to `all` and is an address
   * the page does not have. */
  #takeProject(key: string): Address {
    const toAll = (): void => {
      const state = heldState();
      if (state.projects.length || state.paths.length) holdState({ projects: [], paths: [] });
    };
    if (this.#folders()) {
      queueMicrotask(toAll);
      return UNKNOWN_ADDRESS;
    }
    const check = new Feed<Report<ProjectRow>>(() => api("usage", "api/projects"), parseReport, () => {
      if (this.#projectCheck !== check || check.loading) return;
      this.#projectCheck = null;
      check.close();
      const good = check.failure === null && !check.gone && check.refused === null ? check.value : null;
      const held = good === null || good.rows.some((row) => row.project === key);
      if (held) holdState({ projects: [key], paths: [], range: { kind: "30d" } });
      else toAll();
      if (sameAddress(this.#at, SESSIONS)) {
        if (held) this.#setAt(SESSIONS);
        else this.#at = UNKNOWN_ADDRESS;
      }
      this.requestUpdate();
    });
    this.#projectCheck = check;
    void check.refresh();
    return SESSIONS;
  }

  /** Whether the project filter is by folder: projects is not installed. */
  #folders(): boolean {
    return !installed("projects");
  }

  protected willUpdate(changed: Map<PropertyKey, unknown>): void {
    if (changed.has("route")) {
      // A new placement opens the piece its route names. Projects and Folders are one
      // section, and the address says the name this install shows. A project's address
      // opens nothing, and sets its filter once usage has said it holds the key.
      const named = parseAddress(this.route);
      this.#projectCheck?.close();
      this.#projectCheck = null;
      const at = named.piece === "project" ? this.#takeProject(named.key) : settled(named, this.#folders());
      // Two sessions side by side open Compare, each with its own tab too.
      if (at.piece === "compare") this.#holdPair({ a: at.a, b: at.b });
      if (sameAddress(at, named) || named.piece === "project") this.#at = at;
      else this.#setAt(at);
      if (at.piece !== "none") refusedWindow = null;
      this.agentsShown = 0;
      this.agentPart = null;
      this.finder = false;
      this.comparePick = false;
      this.#compareFrom = null;
      if (at.piece === "sessions" && at.session !== null && at.harness !== null) {
        openTabs = withTab(openTabs, { harness: at.harness, session: at.session });
      }
    }
    if (tabOf(this.#at) !== "prices") this.#priceForm.close();
    this.#followFrame();
    this.#followOverview();
    this.#followWindow();
    this.#followWindows();
    const drawnFor = JSON.stringify([this.#at, heldState()]);
    if (drawnFor !== this.#drawnFor) {
      if (this.#drawnFor !== null) this.#showCharts();
      this.#drawnFor = drawnFor;
    }
    const status = this.#status;
    if (status === null || !hasBelow(status)) return;
    const update = () => this.requestUpdate();
    const state = heldState();
    const today = this.#today();
    const paths = { figures: figuresPath(state, today),
                    places: placesPath(state, today, this.#folders()), models: modelsPath(state, today) };
    const asked = JSON.stringify(paths);
    if (asked !== this.#asked) {
      this.#asked = asked;
      // Under the same filters the paths change only with a new day. The menus' lists
      // then keep their last value until the new reads answer, so the filter line keeps
      // every filter, and a menu the person opened stays open, while the lists reload.
      const filters = JSON.stringify([state, this.#folders()]);
      const sameFilters = filters === this.#askedFilters;
      this.#askedFilters = filters;
      const last = <V>(feed: Feed<V> | null): V | null => feed?.value ?? null;
      // A menu's list is its own filter's read: under new filters it keeps its last list
      // while its own filter is unset, and its read is the same under every filter.
      const heldPlaces = sameFilters || placesSectionPath(state, today, this.#folders()) === paths.places
        ? last(this.#places) : null;
      const heldModels = sameFilters || modelsSectionPath(state, today) === paths.models ? last(this.#models) : null;
      const allTime = this.#allTime;
      for (const feed of this.#belowFeeds()) if (feed !== allTime) feed.close();
      const figures = paths.figures;
      this.#figures = figures === null ? null : new Feed<Report<DayRow>>(() => api("usage", figures), parseReport, update);
      this.#places = new Feed<Report<ProjectRow>>(() => api("usage", paths.places), parseReport, update)
        .hold(heldPlaces);
      this.#models = new Feed<Report<ModelRow>>(() => api("usage", paths.models), parseReport, update)
        .hold(heldModels);
      for (const feed of this.#belowFeeds()) if (feed !== allTime) void feed.refresh();
    }
    this.#followBoard(state, today);
    this.#followOpened(state, today);
    this.#projects.follow(tabOf(this.#at) === "projects", leading(this.#limits?.value ?? null).lead?.opened ?? null, today,
                          this.#folders());
    this.#pricesTab.follow(tabOf(this.#at) === "prices", today);
    this.#followCompare();
    this.#followClocks();
    // Today's two dearest sessions, for the Cost row, under no filter.
    const mostPath = sessionsPath(START, today, { since: today, until: today }, 2);
    if (mostPath !== this.#mostPath) {
      this.#mostPath = mostPath;
      this.#mostToday?.close();
      this.#mostToday = new Feed<Report<SessionRow>>(() => api("usage", mostPath), parseReport, update);
      void this.#mostToday.refresh();
    }
    // All time's figure is asked when the Range menu first opens, and again under new filters.
    const allTime = allTimePath(state);
    if ((this.menu === "range" || this.#askedAllTime !== null) && allTime !== this.#askedAllTime) {
      this.#askedAllTime = allTime;
      this.#allTime?.close();
      this.#allTime = new Feed<Report<DayRow>>(() => api("usage", allTime), parseReport, update);
      void this.#allTime.refresh();
    }
  }

  /** The frame's own reads: the models with no price over the last 30 days, and the
   * leading window's readings, asked again when the window's reading changes. */
  #followFrame(): void {
    const status = this.#status;
    const update = () => this.requestUpdate();
    const today = this.#today();
    const unpriced = status !== null && hasBelow(status) ? unpricedPath(today) : null;
    if (unpriced !== this.#unpricedPath) {
      this.#unpricedPath = unpriced;
      this.#unpriced?.close();
      this.#unpriced = unpriced === null ? null
        : new Feed<Report<ModelRow>>(() => api("usage", unpriced), parseReport, update);
      void this.#unpriced?.refresh();
    }
    const lead = leading(this.#limits?.value ?? null).lead;
    const path = lead === null || lead.window_minutes === null ? null
      : `api/readings?${new URLSearchParams({ harness: lead.harness, limit_id: lead.limit_id,
                                              minutes: String(lead.window_minutes) }).toString()}`;
    const key = lead === null ? null : `${path} ${lead.observed_at ?? ""}`;
    if (path !== this.#readingsPath) {
      this.#readingsPath = path;
      this.#readings?.close();
      this.#readings = path === null ? null : new Feed<Readings>(() => api("usage", path), parseReadings, update);
      void this.#readings?.refresh();
    } else if (key !== this.#readingsKey) {
      void this.#readings?.refresh();
    }
    this.#readingsKey = key;
    this.#followFinder(today);
  }

  /** Overview's reads follow the leading window and the other windows the limits hold:
   * each is asked when its window changes and again when its reading does. */
  #followOverview(): void {
    const update = () => this.requestUpdate();
    const limits = this.#limits?.value ?? null;
    const { lead, others } = leading(limits);
    const windowPathOf = lead === null || lead.window_minutes === null ? null
      : windowPath({ harness: lead.harness, limit: lead.limit_id, minutes: lead.window_minutes });
    const status = this.#status;
    const periods = lead === null || status === null || !hasBelow(status) ? null : periodsPath(lead);
    const key = lead === null ? null : `${lead.harness}/${lead.limit_id}/${lead.observed_at ?? ""}`;
    const again = key !== this.#overviewKey;
    this.#overviewKey = key;
    if (windowPathOf !== this.#leadWindowPath) {
      this.#leadWindowPath = windowPathOf;
      this.#leadWindow?.close();
      this.#leadWindow = windowPathOf === null ? null
        : new Feed<OpenedWindow>(() => api("usage", windowPathOf), parseWindow, update);
      void this.#leadWindow?.refresh();
    } else if (again) void this.#leadWindow?.refresh();
    if (periods !== this.#periodsPath) {
      this.#periodsPath = periods;
      this.#periods?.close();
      this.#periods = periods === null ? null : new Feed<Periods>(() => api("usage", periods), parsePeriods, update);
      void this.#periods?.refresh();
    } else if (again) void this.#periods?.refresh();
    // Each other window's readings, for its `flat since`.
    const rows = lead === null || limits === null ? [] : otherRows(limits.rows, lead, others);
    const wanted = new Map<string, string>();
    for (const row of rows) {
      const path = row.state === "fresh" ? readingsPath(row) : null;
      if (path !== null) wanted.set(path, `${path} ${row.observed_at ?? ""}`);
    }
    for (const [path, feed] of this.#otherReadings) {
      if (!wanted.has(path)) {
        feed.close();
        this.#otherReadings.delete(path);
      }
    }
    for (const [path, seen] of wanted) {
      const held = this.#otherReadings.get(path);
      if (held === undefined) {
        const feed = new Feed<Readings>(() => api("usage", path), parseReadings, update);
        this.#otherReadings.set(path, feed);
        this.#otherSeen.set(path, seen);
        void feed.refresh();
      } else if (this.#otherSeen.get(path) !== seen) {
        this.#otherSeen.set(path, seen);
        void held.refresh();
      }
    }
    this.#followOverviewBelow(lead, again);
  }

  /** The reads under Overview's head, made only while something is counted: what a point
   * of the leading window cost, its dearest sessions, the daily chart's own 30 days with
   * no filter (so Sessions' filters don't move it), its token classes, the projects and
   * one daily read each while it is split by project, and the calendar's days. The
   * window's reads are asked again with its reading. */
  #followOverviewBelow(lead: ReturnType<typeof leading>["lead"], again: boolean): void {
    const status = this.#status;
    const below = status !== null && hasBelow(status);
    const today = this.#today();
    const folders = this.#folders();
    const read = <V>(name: string, path: string | null, parse: (data: unknown) => V | null, fresh = false) =>
      this.#ovRead(name, below ? path : null, parse, fresh);
    read("perPercent", lead === null ? null : perPercentPath(lead), parsePerPercent, again);
    const opened = lead === null ? null : lead.opened ?? this.#readings?.value?.opened ?? null;
    read("dearest", opened === null ? null : dearestPath(opened), parseReport, again);
    read("chart", chartPath(START, today), parseReport);
    read("chartTerms", chartTermsPath(START, today), parseReport);
    read("terms", termsSectionPath(START, today), parseReport);
    const byProject = overviewState.measure === "cost" && overviewState.split === "project";
    const places = read("places", byProject ? placesSectionPath(START, today, folders) : null, parseReport);
    const projects = byProject ? chartProjects((places?.value ?? null) as Report<ProjectRow> | null, folders) : [];
    for (let i = 0; i < PROJECT_MARKS; i++) {
      const one = projects[i];
      const state = one === undefined ? null : { ...START, ...(folders ? { paths: [one.key] } : { projects: [one.key] }) };
      read(`project${i}`, state === null ? null : chartPath(state, today), parseReport);
    }
    const periods = this.#periods?.value ?? null;
    read("calendar", periods === null ? null : calendarPath(periods, today, times), parseReport, again);
    // Each running launch's session under no filter, for the row on those past their 2× mark.
    const launched = this.#running();
    const running = launched === null ? [] : runningReads(launched, START, today);
    const wanted = new Set(running.map((one) => `${RUNNING_READ}${one.key}`));
    for (const name of [...this.#ovReads.keys()]) {
      if (name.startsWith(RUNNING_READ) && !wanted.has(name)) this.#ovRead(name, null, parseReport, false);
    }
    for (const one of running) read(`${RUNNING_READ}${one.key}`, one.path, parseReport);
  }

  /** What needs a look: the row for the running sessions past their 2× mark, as the row
   * that asks for an act. Cache's word on a session, cold and its resume cost, comes only
   * with cache installed. The models with no price are `unpricedNotice`'s. */
  #looks(today: string): Look[] {
    const launched = this.#running();
    const records = installed("cache") ? this.#records() : null;
    const now = this.#clocks?.now() ?? Date.now() / 1000;
    const past: PastSession[] = [];
    for (const one of launched === null ? [] : runningReads(launched, START, today)) {
      const report = this.#ov<Report<AgentRow>>(`${RUNNING_READ}${one.key}`);
      const launch = launched?.get(one.key) ?? null;
      const name = sessionName(report?.ref ?? { harness: one.harness, name: null, folder: null, started: null }, today,
                               times, launch).name;
      const cache = installed("cache") ? cacheState(clockOf(records, one.harness, one.session), launch?.cache ?? null, now)
        : null;
      const session = pastSession({ harness: one.harness, session: one.session }, name, report, cache);
      if (session !== null) past.push(session);
    }
    const row = pastLook(past);
    return row === null ? [] : [row];
  }

  /** One of Overview's reads by its name: asked when its path changes, again when `fresh`,
   * closed with no path. */
  #ovRead<V>(name: string, path: string | null, parse: (data: unknown) => V | null, fresh: boolean): Feed<V> | null {
    const held = this.#ovReads.get(name);
    if (held !== undefined && held.path === path) {
      if (fresh) void held.feed.refresh();
      return held.feed as Feed<V>;
    }
    held?.feed.close();
    this.#ovReads.delete(name);
    if (path === null) return null;
    const feed = new Feed<V>(() => api("usage", path), parse, () => this.requestUpdate());
    this.#ovReads.set(name, { path, feed: feed as Feed<unknown> });
    void feed.refresh();
    return feed;
  }

  /** The value of one of Overview's reads; null before it answers. */
  #ov<V>(name: string): V | null {
    return (this.#ovReads.get(name)?.feed.value ?? null) as V | null;
  }

  #otherSeen = new Map<string, string>();

  #closeOverview(): void {
    this.#leadWindow?.close();
    this.#periods?.close();
    for (const feed of this.#otherReadings.values()) feed.close();
    this.#otherReadings.clear();
    this.#otherSeen.clear();
    this.#leadWindow = this.#periods = null;
    this.#leadWindowPath = this.#periodsPath = this.#overviewKey = null;
    for (const one of this.#ovReads.values()) one.feed.close();
    this.#ovReads.clear();
  }

  /** Overview's head: the leading window with its curve, pace and other windows, the fill
   * line while the band holds something else, and this window's cost so far. Null with
   * no leading window, when the Cost rows lead instead. */
  #overviewHead(frame: ReturnType<typeof frameModel>, opened: { key: string; model: OpenedLimit } | null, today: string) {
    const lead = frame.leading.lead;
    const limits = this.#limits;
    if (lead === null || limits === null) return null;
    const direct = lead.source === "claude-usage";
    const readings = direct ? null : this.#readings?.value ?? null;
    const now = limits.now();
    const ref = direct ? null : this.#leadWindow?.value?.readings?.last.session ?? null;
    const reader = ref === null ? null : sessionName(ref, today, times, launchOf(this.#running(), ref)).name;
    const head = headModel({ lead, recentMinutes: readings?.recent_minutes ?? null, reader, now, today: frame.today }, times);
    const offered = basesOffered(readings);
    const basis = basisShown(overviewState.basis, offered);
    const byPath = new Map<string, Readings | null>();
    const rows = otherRows(limits.value?.rows ?? [], lead, frame.leading.others);
    for (const row of rows) {
      const path = readingsPath(row);
      const value = path === null ? null : this.#otherReadings.get(path)?.value ?? null;
      byPath.set(`${row.harness}/${row.limit_id}/${row.window_minutes ?? ""}`, value);
    }
    const acts: OverviewActs = {
      follow: (event, address) => this.#follow(event, address),
      pickBasis: (picked) => { overviewState.basis = picked; this.requestUpdate(); },
      working: (key) => (opened !== null && opened.key === key ? this.#opened(opened.model) : nothing),
      changed: () => this.requestUpdate(),
    };
    // The curve fills its box, beside the pace's 300 px column on a wide page.
    const wide = !window.matchMedia("(max-width: 720px)").matches;
    const width = Math.max(240, this.width - 34 - (wide ? 332 : 0));
    const meter = stripMeter(lead, now, frame.today, times);
    const cost = costFigure(this.#periods?.value ?? null);
    const fill = frame.band?.kind === "fill" ? null : frame.fill;
    return html`${headView({
      head, lead: lead.window_minutes === null ? null : { harness: lead.harness, limit: lead.limit_id, minutes: lead.window_minutes },
      openKey: opened?.key ?? null,
      meter: meter === null ? null : { value: meter.value, tick: meter.tick, label: meter.label },
      curve: readings === null ? null : curveDraw(readings, basis, width, frame.today, times),
      others: otherLines(rows, byPath, now, frame.today, times), pace: readings === null || basis === null ? null
        : paceWords(readings, basis, frame.today, times), offered, basis, recentMinutes: readings?.recent_minutes ?? null,
    }, acts)}
      ${fill === null ? nothing : fillView(fill)}
      ${cost === null ? nothing : costFigureView(cost, (why) => this.#notWhole(why))}`;
  }

  /** Overview under its head: what needs a look, what the rest of the window buys, then
   * the history: the daily chart of the last 30 days with its switches, each reset dashed
   * and `+?` over a day not whole, Token kinds, the calendar, and the window's dearest
   * sessions. */
  #overviewBelow(frame: ReturnType<typeof frameModel>, today: string) {
    const acts: OverviewActs = {
      follow: (event, address) => this.#follow(event, address),
      pickBasis: (picked) => { overviewState.basis = picked; this.requestUpdate(); },
      working: () => nothing,
      changed: () => this.requestUpdate(),
    };
    const folders = this.#folders();
    const looks = this.#looks(today);
    const unpriced = unpricedNotice(this.#unpriced?.value ?? null);
    const buys = buysModel(this.#ov<PerPercent>("perPercent"), frame.today, times);
    const dearest = dearestModel(this.#ov<Report<SessionRow>>("dearest"),
                                 (row) => sessionName(row, today, times, launchOf(this.#running(), row)).name);
    const { measure, split } = overviewState;
    const daily = this.#ov<Report<DayRow>>("chart");
    let report = daily;
    let terms = this.#ov<Report<TermsRow, TermsTotal>>("chartTerms");
    if (measure === "cost" && split === "project") {
      const projects = chartProjects(this.#ov<Report<ProjectRow>>("places"), folders);
      report = this.#ov("places") === null ? null
        : projectReport(daily, projects.map((one, i) => ({ label: one.label, report: this.#ov<Report<DayRow>>(`project${i}`) })));
      terms = null;
    }
    const drawn = report === null ? null
      : chartGroup(report, START.range, measure, today, this.tabled, terms, split === "class" ? "class" : "model", times);
    const group = drawn === null ? null : { ...drawn, label: EACH_DAY };
    const periods = this.#periods?.value ?? null;
    const bars = group?.parts.find((part) => part.chart !== null)?.chart?.bars ?? [];
    const key = chartKey(periods, bars, times);
    const marks = (draw: ChartDraw) => svg`${resetMarks(periods, draw.bars, LOCAL_DAY.start, times).map((x) =>
      svg`<line class="rst" data-part="reset" x1=${x} x2=${x} y1="0" y2=${draw.axis}></line>`)}${draw.bars
      .filter((bar) => bar.outline !== null).map((bar) => svg`<text class="nw" data-part="not-whole"
        x=${bar.x + bar.width / 2} y=${Math.max(9, bar.y - 3)} text-anchor="middle">+?</text>`)}`;
    const top = historyTop(dearest, historySwitches(measure, split, folders), acts);
    const calendar = calendarModel(periods, this.#ov<Report<DayRow>>("calendar"), today, dayClock(times));
    const stale = [...this.#ovReads.values()].some((one) => one.feed.stale);
    const kinds = this.#kinds(kindsSection(this.#ov<Report<TermsRow, TermsTotal>>("terms")),
                              (this.#ovReads.get("terms")?.feed ?? null) as Feed<unknown> | null);
    return html`<div class=${stale ? "grps below stale" : "grps below"} data-part="below">
      ${looks.length === 0 && unpriced === null ? nothing
        : looksView(looks, unpriced, acts, actsHere() ? (model) => this.#priceIt(model) : null)}
      ${buys === null ? nothing : buysView(buys, acts)}
      ${group !== null ? this.#chartGroup(group, { top, marks, key }) : measure === "cost" && split === "project"
        ? html`<section class="grp" data-group="chart"><div class="gk">${EACH_DAY}</div>
          <div class="gl">${top}<p class="none" data-part="reading">${READING}</p></div></section>` : nothing}
      ${kinds}
      ${calendar === null ? nothing : calendarView(calendar, acts)}
      ${dearest === null || dearest.rows.length === 0 ? nothing : dearestView(dearest, acts)}
    </div>`;
  }

  /** The Windows tab's reads, made while the tab shows and closed when it is left. */
  #followWindows(): void {
    const status = this.#status;
    if (tabOf(this.#at) !== "windows" || status === null || !hasBelow(status)) {
      this.#windowsReads?.close();
      this.#windowsReads = null;
      return;
    }
    this.#windowsReads ??= new WindowsReads((path) => api("usage", path), () => this.requestUpdate());
    this.#windowsReads.follow(periodsWindow(this.#limits?.value ?? null), this.#today());
  }

  /** The Sessions tab's reads are open while it shows, and closed as it is left. */
  #followBoard(state: PageState, today: string): void {
    if (tabOf(this.#at) !== "sessions") {
      this.#closeBoard();
      return;
    }
    this.#tab.follow(this.#tabFacts(state, today));
  }

  /** The Sessions tab: its list, chips, running rows and cache's records. */
  #tab = new SessionsTab(() => this.requestUpdate());

  /** What the Sessions tab reads and draws under. */
  #tabFacts(state: PageState, today: string): TabFacts {
    const limits = this.#limits;
    const launched = this.#launched;
    return {
      state, today,
      lead: limits === null || (limits.value === null && limits.loading) ? undefined : leading(limits.value).lead,
      launched: launched === null ? null : launched.loading ? undefined : this.#running(),
      projects: !this.#folders(),
      home: this.#places?.value?.home ?? null,
    };
  }

  /** What the Sessions tab asks of the page: a row opens its session's tab, two checked
   * rows open Compare, and the range menu is the filter line's own. */
  #tabActs(line: FilterLine | null): TabActs {
    return {
      open: (one) => this.open(sessionAddress(one.harness, one.session)),
      compare: (a, b) => navigate("usage", addressRoute({ piece: "compare", a, b })),
      menu: (menu) => (line === null ? nothing : html`<span class="filt">${this.#filter(menu, line)}</span>`),
    };
  }

  #closeBoard(): void {
    this.#tab.close();
  }

  /** The opened session's reads follow the address, the list it was opened from, the
   * range and the filters; the restart point is asked with them. */
  #followOpened(state: PageState, today: string): void {
    const at = this.#at;
    if (at.piece !== "sessions" || at.session === null || at.harness === null) {
      this.#closeOpened();
      return;
    }
    const keys = openedKeys(state, today, null, at.harness);
    const paths = openedPaths(at.session, keys);
    const restart = restartPath(at.harness, at.session);
    const key = JSON.stringify(paths);
    const update = () => this.requestUpdate();
    if (key !== this.#openedKey) {
      this.#closeOpened();
      this.#openedKey = key;
      this.#openedReads = {
        requests: new Feed<Report<RequestRow, RequestsTotal>>(() => api("usage", paths.requests), parseReport, update),
        terms: new Feed<Report<TermsRow, TermsTotal>>(() => api("usage", paths.terms), parseReport, update),
        session: new Feed<Report<AgentRow>>(() => api("usage", paths.session), parseReport, update),
        restart: new Feed<RestartPoint>(() => api("usage", restart), parseRestartPoint, update),
      };
      for (const feed of [this.#openedReads.requests, this.#openedReads.terms, this.#openedReads.session,
                          this.#openedReads.restart]) void feed.refresh();
    }
    // The opened subagent's requests, with the session's query.
    const agent = at.agent === null || at.agent === MAIN ? null : agentPath(at.session, at.agent, keys);
    if (agent !== this.#agentPath) {
      this.#closeAgent();
      this.#agentPath = agent;
      if (agent !== null) {
        this.#agentRead = new Feed<Report<RequestRow, RequestsTotal>>(() => api("usage", agent), parseReport, update);
        void this.#agentRead.refresh();
      }
    }
  }

  /** Compare's reads follow its pair: each side's agents and main-agent requests over the
   * session's whole life. */
  #followCompare(): void {
    const at = this.#at;
    if (at.piece !== "compare") {
      this.#closeCompare();
      return;
    }
    const key = JSON.stringify([at.a, at.b]);
    if (key === this.#compareKey) return;
    this.#closeCompare();
    this.#compareKey = key;
    const update = () => this.requestUpdate();
    this.#compareReads = [at.a, at.b].map((side) => {
      const paths = openedPaths(side.session, [["harness", side.harness]]);
      return {
        requests: new Feed<Report<RequestRow, RequestsTotal>>(() => api("usage", paths.requests), parseReport, update),
        session: new Feed<Report<AgentRow>>(() => api("usage", paths.session), parseReport, update),
      };
    });
    for (const side of this.#compareReads) for (const feed of [side.requests, side.session]) void feed.refresh();
  }

  #closeCompare(): void {
    for (const side of this.#compareReads ?? []) for (const feed of [side.requests, side.session]) feed.close();
    this.#compareReads = null;
    this.#compareKey = null;
  }

  /** Cache's clock records are read, with cache installed, from the first time a
   * session's tab or Compare opens, or Overview shows while a launch runs, and followed
   * on its topic at the desk. */
  #followClocks(): void {
    if (this.#clocks !== null || !installed("cache")) return;
    const tab = tabOf(this.#at);
    const running = tab === "overview" && (this.#running()?.size ?? 0) > 0;
    if (tab !== COMPARE_TAB && sessionOfTab(tab) === null && !running) return;
    const clocks = new Feed<Clocks>(() => api("cache", CLOCKS_PATH), parseClocks, () => this.requestUpdate());
    this.#clocks = clocks;
    void clocks.refresh().then(() => {
      if (this.#clocks === clocks && !gateway()) {
        this.#stops.push(subscribe("cache", CLOCKS_TOPIC, (data) => clocks.topic(data)));
      }
    });
  }

  /** Cache's records as the page draws them: null without cache, before its first answer
   * and while its last read failed. */
  #records(): Clocks | null {
    const feed = this.#clocks;
    if (feed === null || feed.failure !== null || feed.refused !== null || feed.gone) return null;
    return feed.value;
  }

  #closeAgent(): void {
    this.#agentRead?.close();
    this.#agentRead = null;
    this.#agentPath = null;
  }

  #openedFeeds(): { close(): void; refresh(): Promise<void> }[] {
    const opened = this.#openedReads;
    return [...(opened === null ? [] : [opened.requests, opened.terms, opened.session, opened.restart]),
            ...(this.#compareReads ?? []).flatMap((side) => [side.requests, side.session]),
            this.#agentRead].filter((feed) => feed !== null);
  }

  #closeOpened(): void {
    const opened = this.#openedReads;
    if (opened !== null) for (const feed of [opened.requests, opened.terms, opened.session, opened.restart]) feed.close();
    this.#openedReads = null;
    this.#openedKey = null;
    this.#closeAgent();
  }

  #indexEvent(data: unknown): void {
    const event = parseIndexEvent(data);
    if (event === null) return;
    this.#event = event;
    this.#events += 1;
    if (!event.running) {
      this.#showCharts();
      void this.#status?.refresh();
      this.#readCountedAgain();
    }
    this.requestUpdate();
  }

  /** Reads again every figure the index and the price table give: after a pass, and after
   * a price is saved. */
  #readCountedAgain(): void {
    void this.#daily?.refresh();
    for (const feed of [...this.#belowFeeds(), ...this.#projects.feeds(), ...this.#pricesTab.feeds(), this.#window, this.#mostToday,
                        this.#unpriced, ...this.#openedFeeds()]) void feed?.refresh();
    void this.#periods?.refresh();
    for (const one of this.#ovReads.values()) void one.feed.refresh();
    this.#windowsReads?.refresh();
    this.#tab.refresh();
    this.requestUpdate();
  }

  /** `Price it` and `Add a price for it`: Prices, with the price form open for `model`. */
  #priceIt(model: string): void {
    this.open({ piece: "prices" });
    if (this.#priceForm.model !== model) this.#priceFocus = true;
    this.#priceForm.start(model);
    this.requestUpdate();
  }

  /** Hangs the price form from the act for its model, else from the top of Prices, and
   * gives its first box the focus once it has opened. */
  #placePriceForm(): void {
    const model = this.#priceForm.model;
    const pop = this.renderRoot.querySelector<PopoverElement>("moxi-ui-popover.price");
    if (model === null || pop === null) return;
    const anchor = [...this.renderRoot.querySelectorAll<HTMLElement>("[data-act=add-price]")]
      .find((act) => act.dataset.model === model) ?? this.renderRoot.querySelector("[data-part=prices] [data-part=range-line]");
    if (anchor !== null && pop.anchor !== anchor) pop.anchor = anchor;
    if (!this.#priceFocus) return;
    const box = pop.querySelector("moxi-ui-form")?.shadowRoot?.querySelector<HTMLInputElement>("input");
    if (box === undefined || box === null) return;
    this.#priceFocus = false;
    box.focus();
  }

  /** The price form was closed: the focus goes back to the act that opened it, if it is
   * still there. */
  #priceFormClosed(model: string): void {
    this.requestUpdate();
    void this.updateComplete.then(() => [...this.renderRoot.querySelectorAll<HTMLElement>("[data-act=add-price]")]
      .find((act) => act.dataset.model === model)?.focus());
  }

  /** Every chart shows its chart again, not its table. */
  #showCharts(): void {
    if (this.tabled.size > 0) this.tabled = new Set();
    this.heatTable = false;
  }

  async #askPass(): Promise<void> {
    this.#pass = null;
    const seen = this.#events;
    const outcome = passOutcome(await api("usage", "api/pass", {}));
    if (this.#status === null) return;
    this.#pass = passLine(outcome);
    if (outcome.outcome === "started" && this.#events === seen) {
      // The topic hasn't said yet that the pass began; a short pass may have begun and
      // ended before this answer came, and then its events already told.
      this.#event = { running: true, last_pass: this.#event?.last_pass ?? null, note: null };
    }
    this.requestUpdate();
  }

  async #copyId(text: string): Promise<void> {
    try {
      await navigator.clipboard.writeText(text);
      this.copiedId = true;
    } catch {
      this.copiedId = false;
    }
  }

  async #copy(text: string): Promise<void> {
    try {
      await navigator.clipboard.writeText(text);
      this.copied = true;
    } catch {
      this.copied = false;
    }
  }

  /** A chart drawn oldest first in a box narrower than it (`.scroll.from-end`) opens
   * scrolled to its right end, the newest, once for each box drawn. */
  protected updated(): void {
    for (const box of this.renderRoot.querySelectorAll<HTMLElement>(".scroll.from-end:not([data-ended])")) {
      box.dataset.ended = "";
      box.scrollLeft = box.scrollWidth;
    }
    this.#placePriceForm();
  }

  render() {
    const limits = this.#limits;
    const status = this.#status;
    const daily = this.#daily;
    if (limits === null || status === null || daily === null) return nothing;
    const state = heldState();
    const today = this.#today();
    const others: OtherRead[] = [];
    const other = (what: string, read: OtherRead["read"] | null): void => {
      if (read !== null) others.push({ what, read, report: true });
    };
    other("The range's figures", this.#figures);
    other(this.#folders() ? "The folders" : "The projects", this.#places);
    other("The models", this.#models);
    other("The Sessions table", this.#tab.feed);
    other("Today's dearest sessions", this.#mostToday);
    other("The opened session's requests", this.#openedReads?.requests ?? null);
    other("The opened session's cost terms", this.#openedReads?.terms ?? null);
    other("The opened session's agents", this.#openedReads?.session ?? null);
    other("The opened subagent's requests", this.#agentRead);
    others.push(...this.#projects.others(), ...this.#pricesTab.others());
    for (const side of this.#compareReads ?? []) {
      other("A compared session's requests", side.requests);
      other("A compared session's agents", side.session);
    }
    const restart = this.#openedReads?.restart ?? null;
    if (restart !== null) others.push({ what: "The restart point", read: restart, report: false });
    const windowRead = this.#window ?? refusedWindow;
    if (windowRead !== null) others.push({ what: "The opened limit", read: windowRead, report: false });
    const at = this.#at;
    const openedSource = at.piece === "limit" ? openedRow(limits.value?.rows ?? [], at) : null;
    const opened = at.piece !== "limit" || openedSource === null ? null : {
      key: `${at.harness}/${at.limit}/${at.minutes}`,
      model: openedLimit({ window: this.#window?.value ?? null, loading: this.#window?.loading ?? true,
                           row: openedSource, now: limits.now(),
                           name: (ref) => sessionName(ref, today, times, launchOf(this.#running(), ref)).name }, times),
    };
    if (this.#unpriced !== null) others.push({ what: "The unpriced models", read: this.#unpriced, report: true });
    if (this.#readings !== null) others.push({ what: "The leading window's readings", read: this.#readings, report: false });
    if (this.#leadWindow !== null) others.push({ what: "The leading window", read: this.#leadWindow, report: false });
    if (this.#periods !== null) others.push({ what: "The leading window's cost by window", read: this.#periods, report: false });
    for (const [name, one] of this.#ovReads) {
      const what = name.startsWith(RUNNING_READ) ? RUNNING_WHAT : OVERVIEW_READS[name.replace(/\d+$/, "")];
      others.push({ what: what ?? "Overview's history", read: one.feed,
                    report: name !== "perPercent" });
    }
    for (const one of this.#windowsReads?.named() ?? []) others.push({ ...one, report: false });
    const tab = tabOf(at);
    this.#nameTabs(today);
    const frame = frameModel({
      limits, status, daily, event: this.#event, pass: this.#pass, most: this.#most(today),
      listed: tab === "sessions" ? this.#tab.listed() : null, others,
      unknownAddress: at.piece === "unknown", now: limits.now(), tab, folders: this.#folders(),
      unpriced: unpricedOf(this.#unpriced?.value ?? null), recentMinutes: this.#readings?.value?.recent_minutes ?? null,
      sessionTabs: [...(comparePair === null ? [] : [compareTab([this.#tabLabel(comparePair.a).label,
                                                               this.#tabLabel(comparePair.b).label])]),
                    ...openTabs.map((one) => this.#tabLabel(one))],
    }, times);
    this.#frameCounted = frame.nothing === null;
    const summary = headerSummary({ lead: frame.leading.lead, cost: costFigure(this.#periods?.value ?? null)?.figure ?? null,
                                    lastPass: frame.status?.lastPass ?? null, today: frame.today }, times);
    return html`
      <header class="moxi-header" data-part="header"><div>
        <h1 class="moxi-title">${USAGE_TITLE}</h1>
        ${summary.length === 0 ? nothing : html`<p class="moxi-summary" data-part="summary">${summary.map((piece, i) =>
          html`${i === 0 ? nothing : html`<span class="sep">·</span>`}<span data-piece=${piece.key}>${
            piece.strong === null ? nothing : html`<b>${piece.strong}</b>`}${piece.text}</span>`)}</p>`}
      </div></header>
      ${frame.band === null ? nothing : this.#band(frame.band)}
      ${this.#strip(frame.strip, meterBeside(this.width) ? frame.meter : null, tab)}
      ${frame.meter === null || meterBeside(this.width) ? nothing : html`<div class="meterline">${this.#meter(frame.meter, "")}</div>`}
      ${frame.reading === null ? nothing : html`<p class="reading dim" data-part="reading">${frame.reading}</p>`}
      <div class="view" data-part="view" data-tab=${tab}>${this.#view(tab, frame, opened, state, today)}</div>
      ${frame.lines.length || frame.failures.length ? this.#lines(frame.lines, frame.failures) : nothing}
      ${frame.status === null ? nothing : this.#statusLine(frame.status)}
      ${this.finder ? this.#finder(today) : nothing}
      ${this.#priceFormView(tab)}`;
  }

  /** The price form, on Prices while it is open. */
  #priceFormView(tab: string) {
    const model = this.#priceForm.model;
    if (tab !== "prices" || model === null) return nothing;
    return this.#priceForm.view(fillChoices(this.#unpriced?.value ?? null, this.#pricesTab.models(), model),
                                () => this.#priceFormClosed(model));
  }

  /** The open tab's view. While nothing is counted the block that says so stands in for
   * every view, under Overview's limits. */
  #view(tab: string, frame: ReturnType<typeof frameModel>, opened: { key: string; model: OpenedLimit } | null,
        state: PageState, today: string) {
    const groups = frame.limits.groups;
    const head = tab === "overview" && frame.nothing === null ? this.#overviewHead(frame, opened, today) : null;
    const limitsTop = head === null && tab === "overview" && (groups.length || frame.cost) ? html`<div class="grps" data-part="top">
        ${groups.map((group) => this.#group(group, opened))}
        ${frame.cost === null ? nothing : this.#cost(frame.cost)}
      </div>` : nothing;
    if (frame.nothing !== null) {
      return tab === "overview" ? html`${limitsTop}${this.#nothing(frame.nothing)}`
        : html`<div class="old">${limitsTop}${this.#nothing(frame.nothing)}</div>`;
    }
    // Overview draws its own history under its head, with no filter line.
    if (tab === "overview") {
      return html`${head ?? nothing}${limitsTop}${frame.below ? this.#overviewBelow(frame, today) : nothing}`;
    }
    if (tab === "windows") return this.#windowsTab(frame, today);
    const status = this.#status;
    const line = !frame.below ? null : filterLine({
      state, today, figures: this.#figures === null ? this.#daily?.value ?? null : this.#figures.value,
      allTime: this.#allTime?.value ?? null, places: this.#places?.value ?? null, folders: this.#folders(),
      models: this.#models?.value ?? null, lanes: status?.value?.lanes ?? null,
    }, times);
    if (tab === "projects") {
      return this.#projects.view(leading(this.#limits?.value ?? null).lead?.opened ?? null, today, this.#folders(), {
        sessionsHref: addressPath(SESSIONS), open: (event, patch) => this.#filterTo(event, patch),
        table: (table) => this.#table(table),
      });
    }
    if (tab === "prices") {
      const terms = this.#pricesTab.terms();
      const part = this.pricesPart;
      const act = (key: PricesPart, label: string) => html`<button type="button" class="moxi-button moxi-small"
        data-act=${key} aria-expanded=${String(part === key)} @click=${() => this.#togglePart(key)}>${label}</button>`;
      return this.#pricesTab.view({
        today, modelsAsked: this.#at.piece === "models", table: (table) => this.#table(table),
        acts: html`${act("find", FIND)}${act("bill", BILL)}${act("details", DETAILS)}`,
        under: part === "find" ? this.#find() : part === "bill" ? (terms === null ? nothing : this.#billOf(terms))
          : part === "details" ? this.#details(this.#pricesTab.rates(), terms) : nothing,
        addPrice: actsHere() ? (model, label) => html`<button type="button" class="moxi-button moxi-small"
          data-act="add-price" data-model=${model} aria-haspopup="dialog" @click=${() => this.#priceIt(model)}>${
          label}</button>` : null,
      });
    }
    const session = sessionOfTab(tab);
    if (session !== null) return this.#sessionTab(session.harness, session.session, today);
    if (tab === COMPARE_TAB) return this.#compareTab(today);
    // The Sessions tab draws its own filters and list, the page's whole width.
    if (tab === "sessions") return !frame.below ? nothing : this.#tab.render(this.#tabFacts(state, today), line, this.#tabActs(line));
    return nothing;
  }

  /** Names the open session tabs from what the page has read: the session a tab shows,
   * and the rows of the Sessions table. */
  #nameTabs(today: string): void {
    const name = (ref: { harness: string; session_id: string | null } & Parameters<typeof sessionName>[0]): void => {
      if (ref.session_id === null) return;
      const key = sessionTabKey({ harness: ref.harness, session: ref.session_id });
      if (!openTabs.some((one) => sessionTabKey(one) === key)) return;
      const named = sessionName(ref, today, times, launchOf(this.#running(), ref));
      tabNames.set(key, { label: named.name, title: named.where === null ? named.name : `${named.name} · ${named.where}` });
    };
    for (const read of [this.#openedReads?.session ?? null,
                        ...(this.#compareReads ?? []).map((side) => side.session)]) {
      const ref = read?.value?.ref ?? null;
      if (ref !== null) name(ref);
    }
    for (const row of this.#tab.rows()) name(row);
  }

  /** A session's tab as the strip labels it: its name once a read has named it, else
   * the start of its id. */
  #tabLabel(one: SessionKey): { key: string; label: string; title: string | null } {
    const key = sessionTabKey(one);
    const named = tabNames.get(key);
    return { key, label: named?.label ?? one.session.slice(0, 8), title: named?.title ?? null };
  }

  #band(band: Band) {
    return html`<div class="band" data-part="band" data-kind=${band.kind} role=${band.kind === "index" ? "alert" : "status"}>
      <span class="icon" aria-hidden="true">▲</span><span class="grow"><b>${band.lead}</b>${band.rest === null ? nothing
        : band.kind === "index" ? html` ${band.rest}` : band.rest}</span>
      ${band.act === null || (band.kind === "index" && !actsHere()) ? nothing : html`<button type="button" data-act=${band.kind}
        @click=${() => { if (band.kind === "index") void this.#askPass(); else this.open(NOTHING_OPEN); }}>${band.act}</button>`}
    </div>`;
  }

  #strip(strip: Strip, meter: StripMeter | null, selected: string) {
    return html`<moxi-ui-tabs label="Usage views" data-part="strip"
        @moxi-tab-select=${(event: CustomEvent<TabEvent>) => this.#selectTab(event.detail?.key ?? null)}
        @moxi-tab-close=${(event: CustomEvent<TabEvent>) => this.#closeTab(event.detail?.key ?? null)}>
      ${repeat(strip.tabs, (one) => one.key, (one) => html`<moxi-ui-tab key=${one.key} ?selected=${one.key === selected}
          ?closable=${one.closable} label=${one.name ?? nothing} title=${one.title ?? nothing}>${one.label}${
          one.mark ? html`<span class="mark" aria-hidden="true">●</span>` : nothing}</moxi-ui-tab>`)}
      ${strip.open === null ? nothing : html`<button slot="action" type="button" class="tabs-act" data-part="open-session"
        aria-haspopup="dialog" aria-expanded=${String(this.finder)} title="Open a session (/)"
        @click=${() => { if (this.finder) this.#closeFinder(); else this.#openFinder(); }}>${strip.open}</button>`}
      ${meter === null ? nothing : this.#meter(meter, "end")}
    </moxi-ui-tabs>`;
  }

  /** The leading window's meter: in the strip's `end` slot, or with no slot on a line of
   * its own under the strip. */
  #meter(meter: StripMeter, slot: string) {
    return html`<span slot=${slot || nothing} class="rider" data-part="meter" title=${meter.title ?? nothing}>
        <span>${meter.name} <b>${meter.left}</b></span>
        <moxi-ui-meter value=${meter.value} tick=${meter.tick ?? nothing} label=${meter.label}></moxi-ui-meter>${meter.resets === null ? nothing : html`<span>${meter.resets}</span>`}</span>`;
  }

  /** `+ Open…`: a search, then the running sessions and the dearest, each opening its tab. */
  #finder(today: string) {
    const read = this.#finderRead?.value ?? null;
    const running = [...(this.#running() ?? new Map()).entries()].map(([key, launch]) => {
      const at = key.indexOf("/");
      return { harness: key.slice(0, at), session: key.slice(at + 1), name: launch.name };
    });
    const rows = (read?.rows ?? []).filter((row) => row.session_id !== null).map((row) => ({
      harness: row.harness, session: row.session_id as string,
      name: sessionName(row, today, times, launchOf(this.#running(), row)).name, cost: fmtCost(row.cost),
    }));
    const from = this.#compareFrom;
    const items = finderItems(running, rows, this.finderText.trim().length >= FIND_MIN ? "" : this.finderText)
      .filter((item) => from === null || item.harness !== from.harness || item.session !== from.session);
    const go = (harness: string, session: string, name: string): void => {
      tabNames.set(sessionTabKey({ harness, session }), { label: name, title: name });
      this.#closeFinder();
      this.open(from === null ? sessionAddress(harness, session) : compareAddress({ a: from, b: { harness, session } }));
    };
    const opened = leading(this.#limits?.value ?? null).lead?.opened ?? null;
    const title = from === null ? FINDER_TITLE : COMPARE_WITH;
    return html`<moxi-ui-popover class="finder" label=${title} data-part="finder"
        @moxi-popover-close=${() => this.#closeFinder()}>
      <h3>${title}</h3>
      <input type="search" aria-label=${FINDER_FIND} placeholder=${FINDER_FIND} .value=${this.finderText}
        @input=${(event: Event) => { this.finderText = (event.target as HTMLInputElement).value; }}
        @keydown=${(event: KeyboardEvent) => {
          if (event.key !== "Enter" || items.length === 0) return;
          event.preventDefault();
          go(items[0].harness, items[0].session, items[0].name);
        }}>
      ${items.length === 0 ? (read !== null && !(this.#finderRead?.loading ?? false)
        ? html`<p class="foot" data-part="finder-none">${FINDER_NONE}</p>` : nothing)
        : html`<ul>${items.map((item) => html`<li><button type="button" data-session=${`${item.harness}/${item.session}`}
          @click=${() => go(item.harness, item.session, item.name)}><span class="nm">${item.name}</span>${
          item.note === null ? nothing : html`<span class="d">${item.note}</span>`}</button></li>`)}</ul>`}
      <p class="foot">${opened === null ? FINDER_FOOT_DAYS : FINDER_FOOT}</p>
    </moxi-ui-popover>`;
  }

  #statusLine(line: StatusLine) {
    return html`<div class="status" data-part="status" data-state=${line.running ? "running" : "up"}>
      <span class="last" data-last-pass=${line.lastPass === null ? "" : String(line.lastPass)}
        title=${line.files ?? nothing}>${line.read ?? nothing}</span>
      ${line.act === null || !actsHere() ? nothing : html`<button type="button" data-act="pass"
        @click=${() => { void this.#askPass(); }}>${line.act}</button>`}
      <span class="grow"></span>
      <span data-part="prices">${line.prices}</span>
      ${actsHere() ? html`<span data-part="keys">${line.keys}</span>` : nothing}
    </div>`;
  }

  #group(group: LimitGroup, opened: { key: string; model: OpenedLimit } | null) {
    return html`<section class="grp" data-group="limits" data-harness=${group.harness}>
      <div class="gk">${group.name}${group.read === null ? nothing : html`<small>${group.read}</small>`}</div>
      <div class="gl">${group.rows.map((row) =>
        this.#limit(row, opened !== null && opened.key === row.key ? opened.model : null))}</div>
    </section>`;
  }

  /** One window's row. A row that opens is a link to its address; the opened one is a
   * link that closes it, says so at its right, and has its lines under it. */
  #limit(row: LimitRow, opened: OpenedLimit | null) {
    if (row.state === "reset") {
      return html`<div class="lim reset" data-limit=${row.key} data-state="reset">${row.label}${
        row.resets === null ? nothing : html`<span class="sep">·</span>${row.resets}`}</div>`;
    }
    const meter = row.meter;
    const when = [row.fills === null ? null : html`<b>${row.fills}</b>`, row.resets, row.early]
      .filter((part) => part !== null);
    const cells = html`
      <span>${row.label}</span>
      ${meter === null ? html`<span></span>` : html`<svg class="m" role="img" aria-label=${meter.title}
        viewBox="0 0 ${METER.width} ${METER.height}">${svg`<title>${meter.title}</title>
        <rect class="base" x="0" y="4" width=${METER.width} height="1"></rect>
        <rect class="fill" x="0" y="3" width=${METER.width * meter.fill / 100} height="3"></rect>
        ${meter.tick === null ? nothing : svg`<rect class="tick" x=${Math.min(METER.width - 1, METER.width * meter.tick / 100)}
          y="0" width="1" height=${METER.height}></rect>`}`}</svg>`}
      <span class="u">${row.used ?? nothing}</span>
      <span class="w"><span>${when.map((part, i) => html`${i ? ", " : nothing}${part}`)}${
        row.read === null ? nothing : html`${when.length ? html`<span class="sep">·</span>` : nothing}${row.read}`}</span>${
        opened === null ? nothing : html`<span class="x" data-part="close">${opened.close}</span>`}</span>`;
    if (row.route === null || row.minutes === null) {
      return html`<div class="lim" data-limit=${row.key} data-state=${row.state}>${cells}</div>`;
    }
    const target = opened === null ? limitAddress(row.harness, row.limit_id, row.minutes) : NOTHING_OPEN;
    return html`<a class=${opened === null ? "lim" : "lim open"} href=${addressPath(target)} data-limit=${row.key}
      data-state=${row.state} aria-expanded=${String(opened !== null)}
      @click=${(event: MouseEvent) => this.#follow(event, target)}>${cells}</a>${
      opened === null ? nothing : this.#opened(opened)}`;
  }

  /** The lines under an opened limit row. */
  #opened(model: OpenedLimit) {
    const used = model.used;
    if (model.reading === null && model.lines.length === 0 && used === null && model.notes.length === 0) return nothing;
    return html`<div class="det" data-part="opened">
      ${model.reading === null ? nothing : html`<p class="d" data-opened="reading">${model.reading}</p>`}
      ${model.lines.map((line) => html`<div class="r" data-opened=${line.key}>
        <span class="k">${line.label}</span>
        <span class="f">${line.text}${line.dim === null ? nothing : html` <span class="d">· ${line.dim}</span>`}</span>
      </div>`)}
      ${used === null ? nothing : html`<div class="r" data-opened="used">
        <span class="k">${used.label}</span>
        <span class="f">${used.rows.map((row) => html`<div class="ul" data-part="used-row">
          <span>${row.name} <span class="d">· ${row.requests}</span></span><span class="n">${row.cost}</span></div>`)}
          <div class="ul d" data-part="used-total"><span>${used.total}</span><span>${used.cost}</span></div></span>
      </div>`}
      ${model.notes.map((note) => html`<p class="d" data-opened="note">${note}</p>`)}
    </div>`;
  }

  /** A plain press on a link of the page opens its piece in place. */
  #follow(event: MouseEvent, address: Address): void {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    this.open(address);
  }

  #cost(cost: Cost) {
    return html`<section class="grp" data-group="cost">
      <div class="gk">${cost.label}</div>
      <div class="gl">
        ${cost.rows.map((row, i) => html`
          <div class="one" data-cost=${row.key}>
            <span><span class="pk">${row.label}</span><span class="fig" title=${row.why ?? nothing}>${row.figure}</span></span>
            <span class="t" title=${row.beforeWhy ?? nothing}>${row.before}</span>
          </div>
          ${i === 0 && cost.most !== null ? html`<span class="one2 ind" data-part="most">${cost.most}</span>` : nothing}`)}
        <div class="capl" data-part="caption">
          <span>${cost.caption} <a href=${addressPath({ piece: "prices" })}
            @click=${(event: MouseEvent) => this.#follow(event, { piece: "prices" })}>${cost.prices}</a></span>
          ${cost.read === null ? nothing : html`<span data-part="read">${cost.read}</span>`}
        </div>
      </div>
    </section>`;
  }

  /** One filter: its name, the button that says what it is set to, and its menu. */
  #filter(menu: Menu, line: FilterLine) {
    const open = this.menu === menu.key;
    return html`<span class="f" data-filter=${menu.key}><span class="k">${menu.label}</span><span class="anchor">
      <button type="button" class=${menu.set ? "pick set" : "pick"} aria-haspopup="menu" aria-expanded=${String(open)}
        @click=${() => { if (open) this.#closeMenu(); else { this.menu = menu.key; this.custom = false; } }}>${
        menu.value}<span class="v" aria-hidden="true">▾</span></button>
      ${open ? html`<div class="menu" role="menu" aria-label=${menu.label} data-menu=${menu.key}>
        ${menu.items.map((item) => html`${item.ruled ? html`<hr>` : nothing}${this.#item(item)}${
          item.patch === null && this.custom ? this.#custom(line) : nothing}`)}
      </div>` : nothing}</span></span>`;
  }

  /** One entry of a menu. Picking one of several leaves the menu open. */
  #item(item: MenuItem) {
    const patch = item.patch;
    return html`<button type="button" class="it" role=${item.several ? "menuitemcheckbox" : "menuitemradio"}
      aria-checked=${String(item.picked)} data-item=${item.key} @click=${() => {
        if (patch === null) { this.custom = !this.custom; return; }
        if (!item.several) this.#closeMenu();
        holdState(patch);
      }}><span aria-hidden="true">${item.picked ? "✓" : nothing}</span><span>${item.label}</span>${
      item.figure === null ? html`<span></span>` : html`<span class="t">${item.figure}</span>`}</button>`;
  }

  /** The two days of `From … to …`. */
  #custom(line: FilterLine) {
    const days = line.custom;
    const set = (event: Event) => {
      event.preventDefault();
      const form = event.currentTarget as HTMLFormElement;
      const day = (name: string) => (form.elements.namedItem(name) as HTMLInputElement).value;
      const range = customRange(day("since"), day("until"));
      if (range === null) return;
      this.#closeMenu();
      holdState({ range });
    };
    return html`<form class="custom" data-part="custom" @submit=${set}>
      <label>${days.from} <input type="date" name="since" required .value=${days.since /* noqa: MX7 -- a date input's value */}></label>
      <label>${days.to} <input type="date" name="until" required .value=${days.until /* noqa: MX7 -- a date input's value */}></label>
      <button type="submit">${days.act}</button>
    </form>`;
  }

  /** The chart's group: its sentence and its charts, each under its name with its own
   * Table or Chart, or the sentence that nothing was used. */
  #chartGroup(group: ChartGroup,
              extra: { top?: unknown; marks?: (draw: ChartDraw) => unknown; key?: string | null } = {}) {
    // The group's label column is beside the chart only on a wide page, and the group
    // keeps to the column.
    // On Overview the chart fills its section's box.
    const boxed = tabOf(this.#at) === "overview";
    const wide = !boxed && !window.matchMedia("(max-width: 720px)").matches;
    const width = boxed ? Math.max(120, this.width - 34) : Math.max(120, Math.min(this.width, COLUMN_PX) - (wide ? LABEL_PX + 4 : 0));
    // Beside the label column the first day's name may reach left of the chart.
    const hang = wide ? 24 : 0;
    return html`<section class="grp" data-group="chart">
      <div class="gk">${group.label}</div>
      <div class="gl">
        ${extra.top ?? nothing}
        ${group.nothing === null ? nothing : html`<p class="none" data-part="none">${group.nothing}</p>`}
        ${group.sentence === null ? nothing : html`<div class="chartl"><span data-part="sentence">${group.sentence}</span></div>`}
        ${group.parts.map((part) => this.#chartPart(part, width, hang, extra.marks))}
        ${extra.key ? html`<p class="ov-key" data-part="chart-key">${extra.key}</p>` : nothing}
      </div>
    </section>`;
  }

  /** One chart of the group: its name and its Table or Chart, which switches it alone,
   * then the chart or its table. */
  #chartPart(part: ChartPart, width: number, hang: number, marks?: (draw: ChartDraw) => unknown) {
    const flip = () => {
      const tabled = new Set(this.tabled);
      if (!tabled.delete(part.key)) tabled.add(part.key);
      this.tabled = tabled;
    };
    const head = part.name === null && part.toggle === null ? nothing
      : html`<div class="charth" data-chart=${part.key}>${part.name === null ? html`<span></span>`
        : html`<p class="chartn" data-part="chart-name">${part.name}</p>`}${part.toggle === null ? nothing
        : html`<button type="button" class="act" data-part="table-toggle" @click=${flip}>${part.toggle}</button>`}</div>`;
    return html`${head}
      ${part.chart === null ? nothing : this.#oneChart(part.chart, width, hang, marks)}
      ${part.table === null ? nothing : this.#table(part.table)}`;
  }

  /** What the Windows tab's figures call back to the page for. */
  #windowsActs: WindowsActs = {
    update: () => this.requestUpdate(),
    openSession: (harness, id, event) => this.#follow(event, sessionAddress(harness, id)),
    sessionHref: (harness, id) => addressPath(sessionAddress(harness, id)),
    name: (ref) => sessionName(ref, this.#today(), times, launchOf(this.#running(), ref)),
  };

  /** The Windows tab. Its 53-week map is under no filter, and a day on it opens Sessions
   * over that day. */
  #windowsTab(frame: ReturnType<typeof frameModel>, today: string) {
    const reads = this.#windowsReads;
    if (reads === null || !frame.below) return frame.cost === null ? nothing : this.#cost(frame.cost);
    const report = reads.heat?.value ?? null;
    const map = report === null ? nothing : this.#heatGroup({ ...heatModel(report, today), sentence: mapSentence(report.tz) },
                                                            report, (day) => {
      const range = customRange(day, day);
      if (range !== null) holdState({ range });
      this.open(SESSIONS);
    });
    return windowsView({ reads, row: periodsWindow(this.#limits?.value ?? null), today, cost: frame.cost, map },
                       this.#windowsActs);
  }

  /** The heat map's group: its name, its sentence and the map, or its table in the
   * map's place. The map is drawn anew for each report, so a cell's focus does not
   * outlast the read it came from. */
  #heatGroup(model: HeatModel, report: Report<DayRow>, picked: ((day: string) => void) | null = null) {
    const draw = heatDraw(model, times);
    const pick = picked ?? ((day: string) => {
      const range = customRange(day, day);
      if (range !== null) holdState({ range });
    });
    const pickByKey = (event: KeyboardEvent, day: string) => {
      if (event.key !== "Enter" && event.key !== " ") return;
      event.preventDefault();
      pick(day);
    };
    return html`<section class="grp" data-group="heat">
      <div class="gk">${HEAT_LABEL}</div>
      <div class="gl">
        <p class="chartn" data-part="chart-name">${model.title}</p>
        <div class="chartl"><span data-part="sentence">${model.sentence}</span>
          <button type="button" class="act" data-part="table-toggle"
            @click=${() => { this.heatTable = !this.heatTable; }}>${this.heatTable ? CHART : TABLE}</button></div>
        ${this.heatTable ? this.#table(model.table) : keyed(report, html`<div class="scroll heat from-end">
          <svg class="ch hm" data-part="heat" role="group" aria-label=${model.aria} width=${draw.width}
            height=${draw.height} viewBox="0 0 ${draw.width} ${draw.height}">${svg`
            ${draw.months.map((month) => svg`<text x=${month.x} y=${HEAT_SIZE.months - 3}>${month.text}</text>`)}
            ${draw.weekdays.map((weekday) => svg`<text x="0" y=${weekday.y} dominant-baseline="middle">${weekday.text}</text>`)}
            ${draw.cells.map((cell) => svg`<rect class="hc h${cell.step}" data-day=${cell.day} data-used=${String(cell.used)}
                x=${cell.x} y=${cell.y} width=${draw.cell} height=${draw.cell} rx="2" tabindex="0" role="button"
                aria-label=${cell.aria} @click=${() => pick(cell.day)}
                @keydown=${(event: KeyboardEvent) => pickByKey(event, cell.day)}><title>${cell.hover}</title></rect>`)}`}</svg></div>
          <p class="scale" data-part="scale" aria-hidden="true">${LESS}${[1, 2, 3, 4, 5].map((step) =>
            html`<svg width="10" height="10"><rect class="hc h${step}" width="10" height="10" rx="2"></rect></svg>`)}${MORE}</p>`)}
      </div>
    </section>`;
  }

  /** One chart of the group: the chart, its caption where it has one, and the legend of
   * what its bars are stacked by. */
  #oneChart(chart: ChartModel, width: number, hang: number, marks?: (draw: ChartDraw) => unknown) {
    return html`${this.#chartSvg(chartDraw(chart, width, hang), chart.aria, marks)}
      ${chart.caption === null ? nothing : html`<p class="chartc" data-part="caption">${chart.caption}</p>`}
      ${chart.series.length === 0 ? nothing : this.#legend(chart.series)}`;
  }

  #legend(series: Series[]) {
    return html`<ul class="legend" data-part="legend">${series.map((item) => html`<li data-key=${item.key}>
      <svg width="9" height="9" aria-hidden="true">${SEG_LINES}<rect class="seg s${item.shade} now" width="9" height="9"
        rx="1"></rect></svg>${item.label}</li>`)}</ul>`;
  }

  #chartSvg(draw: ChartDraw, aria: string, marks?: (draw: ChartDraw) => unknown) {
    return html`<svg class="ch" data-part="chart" role="img" aria-label=${aria} width=${draw.width} height=${draw.height}
      viewBox="0 0 ${draw.width} ${draw.height}">${svg`${SEG_LINES}
      ${draw.grid === null ? nothing : svg`<line class="gr" x1="0" x2=${draw.width} y1=${draw.grid.y} y2=${draw.grid.y}></line>
        <text data-part="top" x="0" y="4">${draw.grid.words}</text>`}
      ${draw.bars.map((bar) => svg`<g data-period=${bar.period} data-whole=${String(bar.outline === null)}>
        <title>${bar.hover}</title>
        ${bar.parts.length === 0
          ? svg`<rect class=${bar.now ? "bar now" : "bar"} x=${bar.x} y=${bar.y} width=${bar.width} height=${bar.height} rx="1"></rect>`
          : bar.parts.map((part) => svg`<rect class="seg s${part.shade}${bar.now ? " now" : ""}" data-key=${part.key}
              x=${bar.x} y=${part.y} width=${bar.width} height=${part.height}></rect>`)}
        ${bar.outline === null ? nothing : svg`<rect class="dash" x=${bar.outline.x} y=${bar.outline.y}
          width=${bar.outline.width} height=${bar.outline.height}></rect>`}
        <rect class="hit" x=${bar.slot.x} y="0" width=${bar.slot.width} height=${draw.axis}></rect>
      </g>`)}
      <line class="ax" x1="0" x2=${draw.width} y1=${draw.axis} y2=${draw.axis}></line>
      ${draw.labels.map((label) => svg`<text class=${label.now ? "v" : ""} x=${label.x} y=${draw.labelY}
        text-anchor=${label.anchor}>${label.text}</text>`)}
      ${draw.value === null ? nothing : svg`<text class="v" data-part="value" x=${draw.value.x} y=${draw.value.y}
        text-anchor=${draw.value.anchor}>${draw.value.text}</text>`}
      ${marks === undefined ? nothing : marks(draw)}`}</svg>`;
  }

  #table(table: Table) {
    return html`<div class="scroll"><table class="moxi-table" data-part="table">
      <thead><tr>${table.columns.map((column) => html`<th class=${column.num ? "moxi-num" : ""}>${column.label}</th>`)}</tr></thead>
      <tbody>${table.rows.map((row) => html`<tr data-row=${row.key}>${row.cells.map((cell, i) =>
        html`<td class=${table.columns[i]?.num ? "moxi-num" : ""}>${cell}${i === table.markAt ? this.#notWhole(row.why) : nothing}</td>`)}</tr>`)}</tbody>
    </table></div>`;
  }

  /** The mark after a figure that is not whole: `*`, `why` on hover, and `, not whole:
   * <why>` in the cell's text for a screen reader. Nothing for a whole figure. */
  #notWhole(why: string | null | undefined) {
    return why ? html`<span class="nw" data-part="not-whole" title=${`Not whole: ${why}`}><span aria-hidden="true">*</span><span
      class="vh">, not whole: ${why}</span></span>` : nothing;
  }

  /** A line that needs the person: the problem icon in the text colour, then its words in
   * heavier type. */
  #need(text: string) {
    return html`<moxi-ui-icon name="problem"></moxi-ui-icon><span class="moxi-need">${text}</span>`;
  }

  /** `most to <session> $4.21, <session> $3.67`: today's two dearest sessions, named. */
  #most(today: string): string | null {
    const rows = this.#mostToday?.value?.rows ?? [];
    const launched = this.#running();
    return mostTo(rows.map((row) => ({ name: sessionName(row, today, times, launchOf(launched, row)).name, cost: row.cost })));
  }

  /** The width a session tab's or Compare's columns leave a chart and a map, by the
   * element's width: side by side over 960px, stacked under it. */
  #tabWidths(): { chart: number; map: number; side: number } {
    const wide = this.width > 960;
    // Each chart and map stands in a box: its padding and edges take 34px.
    return { chart: Math.max(240, (wide ? this.width - 380 - 32 : this.width) - 34),
             map: Math.max(200, (wide ? 380 : this.width) - 34),
             side: Math.max(240, (wide ? Math.floor((this.width - SCALE_PX - 56) / 2) : this.width) - 34) };
  }

  /** A session's own tab: its head with its acts, cache's word on it, the request bars
   * over the context curve with the restart line under it, what the cost went to, the
   * subagents' map and rows, the opened subagent, and the acts under it all. */
  #sessionTab(harness: string, id: string, today: string) {
    const opened = this.#openedReads;
    if (opened === null) return nothing;
    const report = opened.session.value;
    if (report === null) {
      return opened.session.loading ? html`<p class="none" data-part="reading">${READING}</p>` : nothing;
    }
    if (report.rows.length === 0) {
      return html`<moxi-ui-empty data-part="no-requests" icon="session" line=${NO_REQUESTS}></moxi-ui-empty>`;
    }
    const key = { harness, session: id };
    const launch = launchOf(this.#running(), { harness, session_id: id });
    const head = sessionHead(report, report.ref ?? null, harness, today, times, launch);
    const model = openedSession({ harness, id, requests: opened.requests, terms: opened.terms, session: opened.session,
                                  restart: opened.restart, today, effort: launch?.effort ?? null }, times);
    const widths = this.#tabWidths();
    const requests = opened.requests.value;
    const chart = requests === null ? null
      : sessionChart(requests, heldState().measure, widths.chart, this.#textWidth, today, times, TAB_CHART, null,
                     report.marks ?? []);
    const ended = endedWords(report.marks ?? [], report.context?.tokens ?? null, report.context?.window ?? null);
    const point = opened.restart.value;
    const restart = point === null ? null : restartLine(point, report.context?.tokens ?? null);
    const now = this.#clocks?.now() ?? Date.now() / 1000;
    const cache = cacheWord(cacheState(clockOf(this.#records(), key.harness, key.session), null, now), report.context ?? null, report.context?.resume ?? null,
                            now, today, times);
    const went = opened.terms.value === null ? null : wentTo(opened.terms.value);
    const agents = agentsHead(report);
    const map = tabMap(report, widths.map, 210, times);
    const labels = agentLabels(report, times);
    const lines = subagentLines(report, today, times);
    const agent = this.#at.piece === "sessions" ? this.#at.agent : null;
    const shown = shownCount(lines, this.agentsShown, agent);
    const more = moreLine(lines, shown);
    const part = this.sessionPart;
    const act = (which: "table" | "bill", label: string) => html`<button type="button" class="moxi-button moxi-small"
      data-act=${which} aria-expanded=${String(part === which)} @click=${() => { this.sessionPart = part === which ? null : which; }}>${label}</button>`;
    const sessions = installed("sessions") ? model.sessions : null;
    const route = sessions === null ? "" : sessionsPageRoute(sessions.harness, sessions.id);
    return html`<div class="onetab" data-part="session-tab" data-session=${`${harness}/${id}`}>
      <div class="shead">
        <div><h2 data-part="session-name">${head.name}</h2>${head.meta === "" ? nothing
          : html`<p class="meta" data-part="session-meta">${head.meta}</p>`}</div>
        <div class="right">
          <div class="cost" data-part="session-cost" title=${head.why ?? nothing}>${head.cost}</div>
          <div class="sacts">
            <button type="button" class="moxi-button" data-act="compare-with" aria-haspopup="dialog"
              aria-expanded=${String(this.comparePick || (this.finder && this.#compareFrom !== null))}
              @click=${() => this.#compareWith(key)}>${COMPARE_WITH}</button>
            ${sessions === null ? nothing : html`<a class="moxi-button" data-act="open-in-sessions" href=${`/m/sessions/${route}`}
              @click=${(event: MouseEvent) => {
                if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
                event.preventDefault();
                navigate("sessions", route);
              }}>${OPEN_IN_SESSIONS}<moxi-ui-icon name="elsewhere"></moxi-ui-icon></a>`}
          </div>
        </div>
      </div>
      <div class="sbody">
        <section class="moxi-section" data-part="requests">
          <div class="moxi-section-head"><h2>${CHART_HEAD}</h2><span class="moxi-note">${MAIN_ONLY}</span></div>
          <div class="moxi-box sbox">
          ${requests === null ? (opened.requests.loading ? html`<p class="none" data-part="reading">${READING}</p>` : nothing)
            : chart === null ? nothing : this.#sessionChart(chart)}
          ${model.notes.map((note) => html`<p class="snote" data-part="note">${note}</p>`)}
          ${lowerBound(report).map((line) => html`<p class="snote" data-part="lower-bound">${line}</p>`)}
          ${restart === null ? nothing : html`<p class="snote" data-part="restart">${RESTART_LABEL} ${restart.map((one) =>
            one.dim ? one.text : html`<b>${one.text}</b>`)}</p>`}
          ${ended === null ? nothing : html`<p class="sline" data-part="ended">${ended.past ? this.#need(ended.text) : ended.text}</p>`}
          </div>
        </section>
        <div>
          ${went === null ? (opened.terms.loading && opened.terms.value === null
            ? html`<p class="none" data-part="reading">${READING}</p>` : nothing) : this.#wentTo(went)}
          ${agents === null ? nothing : html`<section class="moxi-section" data-part="agents"><div
            class="moxi-section-head" data-part="agents-head"><h2>${agents}</h2>${
            lines.length ? html`<span class="moxi-section-acts"><button type="button" class="moxi-button moxi-quiet moxi-small"
              data-act="agents" aria-expanded=${String(shown > 0)}
              @click=${() => {
                if (shown > 0) {
                  this.agentsShown = 0;
                  if (agent !== null) this.open(sessionAddress(harness, id));
                } else {
                  this.agentsShown = 1;
                }
              }}>${shown > 0 ? HIDE : SHOW}</button></span>` : nothing}</div>
            <div class="moxi-box sbox">
            ${map === null ? nothing : this.#tabMap(map, widths.map, 210, harness, id, agent)}
            ${shown > 0 ? html`<div class="ses" data-list="agents">${lines.slice(0, shown).map((line) =>
              this.#agentRow(harness, id, line, line.agent === agent, labels.get(line.agent) ?? null))}</div>` : nothing}
            ${shown > 0 && more !== null ? html`<div class="more" data-part="more" data-more="agents"><span>${more}</span>
              <button type="button" class="act" data-act="show" @click=${() => { this.agentsShown = shown + AGENTS_PAGE; }}>${
                SHOW}</button></div>` : nothing}
            </div></section>`}
          ${cache === null ? nothing : html`<p class="sline" data-part="cache">${cache.cold ? this.#need(cache.text) : cache.text}</p>`}
        </div>
      </div>
      ${agent === null ? nothing : html`<section class="moxi-section sagent" data-part="opened-agent">
        <div class="moxi-section-head"><h2>${labels.get(agent) ?? agent}</h2></div><div class="moxi-box sbox">${
          this.#agentBody()}</div></section>`}
      <div class="sfoot" data-part="session-acts">
        ${model.table === null ? nothing : act("table", SECTION_TABLE)}
        ${model.bill ? act("bill", BILL) : nothing}
        <button type="button" class="moxi-button moxi-small" data-act="copy-id" @click=${() => { void this.#copyId(id); }}>${
          this.copiedId ? COPIED : COPY_ID}</button>
      </div>
      ${part === "table" && model.table !== null ? html`<div class="under" data-part="session-table"><div class="moxi-box">${
        this.#table(model.table)}</div></div>`
        : part === "bill" && opened.terms.value !== null ? this.#billOf(opened.terms.value) : nothing}
      ${this.comparePick ? this.#comparePicker(key) : nothing}
    </div>`;
  }

  /** `Compare with…`: the other open sessions to pick from, with `Another session…`; with
   * none open, `+ Open…` straight away, its pick compared with this one. */
  #compareWith(key: SessionKey): void {
    if (this.comparePick) {
      this.comparePick = false;
      return;
    }
    const others = openTabs.filter((tab) => tab.harness !== key.harness || tab.session !== key.session);
    if (others.length === 0) {
      this.#openFinder(key);
      return;
    }
    this.finder = false;
    this.comparePick = true;
    void this.updateComplete.then(() => {
      const pop = this.renderRoot.querySelector<PopoverElement>("moxi-ui-popover.pick");
      if (pop === null) return;
      pop.anchor = this.renderRoot.querySelector("[data-act=compare-with]");
      pop.querySelector<HTMLElement>("button")?.focus();
    });
  }

  #comparePicker(key: SessionKey) {
    const others = openTabs.filter((tab) => tab.harness !== key.harness || tab.session !== key.session);
    const close = (): void => {
      this.comparePick = false;
      void this.updateComplete.then(() =>
        this.renderRoot.querySelector<HTMLElement>("[data-act=compare-with]")?.focus());
    };
    return html`<moxi-ui-popover class="pick" label=${COMPARE_WITH} data-part="compare-pick"
        @moxi-popover-close=${close}>
      <h3>${COMPARE_WITH}</h3>
      <ul>${others.map((other) => html`<li><button type="button" data-session=${`${other.harness}/${other.session}`}
        @click=${() => this.open(compareAddress({ a: key, b: other }))}>${this.#tabLabel(other).label}</button></li>`)}
        <li><button type="button" data-act="another" @click=${() => this.#openFinder(key)}>${ANOTHER_SESSION}</button></li>
      </ul>
    </moxi-ui-popover>`;
  }

  /** What the session's cost went to: a bar of the classes' shares, then each class. */
  #wentTo(went: WentTo) {
    let x = 0;
    return html`<section class="moxi-section went" data-part="went">
      <div class="moxi-section-head"><h2>${WENT_TO}</h2></div>
      <div class="moxi-box sbox">
      <svg aria-hidden="true" viewBox="0 0 100 12" preserveAspectRatio="none">${went.classes.map((one) => {
        const at = x;
        x += one.share * 100;
        return svg`<rect class=${`seg${one.shade}`} x=${at} y="0" width=${one.share * 100} height="12"></rect>`;
      })}</svg>
      <ul>${went.classes.map((one) => html`<li data-class=${one.key} title=${one.tiers ?? nothing}>
        <svg aria-hidden="true" viewBox="0 0 10 10"><rect class=${`seg${one.shade}`} width="10" height="10"></rect></svg>
        <span>${one.name}</span><span class="n">${one.cost}</span></li>`)}</ul>
      ${went.harness === null ? nothing : html`<p class="snote">${went.harness}</p>`}
      </div>
    </section>`;
  }

  /** The agents as a map, each cell named by its model and start. A subagent's cell is a
   * button that opens its requests under the tab, or closes them when they are open; with
   * no `harness`, as on Compare, the cells open nothing. */
  #tabMap(map: TabMap, width: number, height: number, harness: string | null, id: string, opened: string | null) {
    return html`<svg class="ch map" data-part="agent-map" role="img" aria-label=${map.aria} width=${width}
      height=${height} viewBox="0 0 ${width} ${height}">${map.cells.map((cell) => {
        const acts = harness !== null && !cell.main;
        const go = (): void => {
          if (harness === null) return;
          this.open(cell.agent === opened ? sessionAddress(harness, id) : sessionAddress(harness, id, cell.agent));
        };
        return svg`<g data-agent=${cell.agent} role=${acts ? "button" : nothing} tabindex=${acts ? 0 : nothing}
            aria-label=${acts ? cell.title : nothing} aria-pressed=${acts ? String(cell.agent === opened) : nothing}
            @click=${acts ? go : nothing} @keydown=${acts ? (event: KeyboardEvent) => {
              if (event.key !== "Enter" && event.key !== " ") return;
              event.preventDefault();
              go();
            } : nothing}>
          <title>${cell.title}</title>
          <rect class=${cell.main ? "cell main" : cell.agent === opened ? "cell on" : "cell"} x=${cell.x} y=${cell.y}
            width=${cell.width} height=${cell.height}></rect>
          ${cell.words.map((text, i) => svg`<text class=${i === 0 ? "v" : ""} x=${cell.x + 4} y=${cell.y + 13 + i * 14}>${text}</text>`)}
        </g>`;
      })}</svg>`;
  }

  /** Compare: each side's head, its request bars and context curve on the scales both
   * share, its subagents' map; then `On one scale`, the figures side by side. */
  #compareTab(today: string) {
    const pair = comparePair;
    const reads = this.#compareReads;
    if (pair === null || reads === null) return nothing;
    const now = this.#clocks?.now() ?? Date.now() / 1000;
    const records = this.#records();
    const keys = [pair.a, pair.b];
    const sides: Side[] = keys.map((key, i) => ({ harness: key.harness, id: key.session, session: reads[i].session.value,
                                                 requests: reads[i].requests.value,
                                                 cache: cacheState(clockOf(records, key.harness, key.session), null, now) }));
    const measure = heldState().measure;
    const scale = sharedScale(sides[0].requests, sides[1].requests, measure);
    const widths = this.#tabWidths();
    const heads = sides.map((side) => sideHead(side, today, times,
                                               launchOf(this.#running(), { harness: side.harness, session_id: side.id })));
    const rows = scaleRows(sides[0], sides[1], installed("cache") && records !== null);
    const marks = marksSentence(sides[0], sides[1], [heads[0].name, heads[1].name]);
    const column = (side: Side, i: number) => {
      const read = reads[i];
      const chart = side.requests === null ? null
        : sessionChart(side.requests, measure, widths.side, this.#textWidth, today, times, COMPARE_CHART, scale,
                       side.session?.marks ?? []);
      const map = side.session === null ? null : tabMap(side.session, widths.side, 120, times);
      const agents = sideAgents(side.session);
      return html`<section class="moxi-section" data-side=${i === 0 ? "a" : "b"}>
        <div class="moxi-section-head"><h2><button type="button" data-act="split" title="Open this session's own tab"
          @click=${() => this.open(sessionAddress(side.harness, side.id))}>${heads[i].name}</button></h2>
        ${heads[i].meta === null ? nothing : html`<span class="moxi-note meta">${heads[i].meta}</span>`}</div>
        <div class="moxi-box sbox">
        ${read.session.value === null && read.session.loading || read.requests.value === null && read.requests.loading
          ? html`<p class="none" data-part="reading">${READING}</p>` : nothing}
        ${side.session !== null && side.session.rows.length === 0 ? html`<p class="dim">${NO_REQUESTS}</p>` : nothing}
        ${chart === null ? nothing : this.#sessionChart(chart)}
        ${agents === null ? nothing : html`<p class="sagents" data-part="side-agents">${agents}</p>`}
        ${map === null ? nothing : this.#tabMap(map, widths.side, 120, null, side.id, null)}
        </div>
      </section>`;
    };
    return html`<div class="cmp" data-part="compare">
      ${sides.map(column)}
      <aside class="moxi-section" data-part="one-scale">
        <div class="moxi-section-head"><h2>${ONE_SCALE}</h2></div>
        <p class="moxi-note">${ONE_SCALE_NOTE}</p>
        <div class="moxi-box"><div class="scroll"><table class="moxi-table">
          <thead><tr><th></th>${heads.map((head) => html`<th scope="col" class="moxi-num">${head.name}</th>`)}</tr></thead>
          <tbody>${rows.map((row) => html`<tr data-row=${row.key}><th scope="row">${row.label}</th>${row.cells.map((cell, i) =>
            html`<td class=${row.larger === i ? "moxi-num larger" : "moxi-num"}>${cell}</td>`)}</tr>`)}</tbody>
        </table></div></div>
        ${marks === null ? nothing : html`<p data-part="marks">${marks}</p>`}
      </aside>
    </div>`;
  }

  /** The width the opened session's lines leave a chart; with `agent`, the width an
   * opened subagent's lines leave one. On a phone the subagents take the whole width. */
  #detWidth(agent = false): number {
    const wide = !window.matchMedia("(max-width: 720px)").matches;
    const left = wide ? 96 + 76 * (agent ? 2 : 1) : 76;
    // The opened subagent stands in a box: its padding and edges take 34px.
    return Math.max(200, this.width - left - (agent ? 34 : 0));
  }

  /** One item of an opened session's or subagent's lines: a line, `Reading…`, or the
   * chart with the notes under it. */
  #detItem(item: Item, chart: unknown, notes: string[]) {
    if (item.kind === "reading") return html`<p class="d" data-part="reading" data-reading=${item.key}>${READING}</p>`;
    if (item.kind === "chart") {
      return chart === nothing ? nothing : html`<div class="r" data-line="chart"><span class="k"></span>
        <span class="f">${chart}${notes.map((note) => html`<p class="d" data-part="note">${note}</p>`)}</span></div>`;
    }
    return this.#line(item, nothing);
  }

  #line(item: Extract<Item, { kind: "line" }>, act: unknown) {
    return html`<div class="r" data-line=${item.key}><span class="k">${item.label}</span>
      <span class="f">${item.parts.map((one: Part) => one.dim ? html`<span class="d">${one.text}</span>` : one.text)}</span>${
      act}</div>`;
  }

  /** One subagent as a two-line row; opened, its requests under it as a session's are.
   * With `label` it is named by it, its id and kind left out, its models beside the label
   * and its first time left to the label, so the row fits the session tab's narrow column;
   * and it opens no body of its own: the session's tab draws the opened subagent under its
   * body. */
  #agentRow(harness: string, id: string, line: AgentLine, open: boolean, label: string | null = null) {
    const target = open ? sessionAddress(harness, id) : sessionAddress(harness, id, line.agent);
    const go = (): void => this.open(target);
    return html`<moxi-ui-row toggles ?open=${open} data-agent=${line.agent} name=${label ?? line.agent}
        where=${label === null ? line.kind : line.models}
        fact=${line.cost} lead=${label === null ? line.models : ""} lead-more=${label === null ? line.first ?? "" : ""}
        rest=${line.figures}
        tail=${line.share ?? ""} @moxi-row-toggle=${go}>
      <a slot="acts" class="do" data-action="open" href=${addressPath(target)} aria-expanded=${String(open)}
        @click=${(event: MouseEvent) => {
          if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
          event.preventDefault();
          go();
        }}>${open ? CLOSE : OPEN}</a>
      ${open && label === null ? this.#agentBody() : nothing}
    </moxi-ui-row>`;
  }

  /** The opened subagent's requests: its requests line, its context, its chart and the
   * notes under it, and `Table`. */
  #agentBody() {
    const read = this.#agentRead;
    if (read === null) return nothing;
    const today = this.#today();
    const model = openedAgent(read, today, times);
    const requests = read.value;
    const chart = requests === null ? null
      : sessionChart(requests, heldState().measure, this.#detWidth(true), this.#textWidth, today, times);
    const table = this.agentPart === "table";
    return html`<div class="det" data-part="agent">
      ${model.items.map((item) => this.#detItem(item,
        chart === null ? nothing : html`<div class="cw">${this.#sessionChart(chart)}</div>`, model.notes))}
      ${model.table === null ? nothing : html`<div class="foot" data-part="agent-acts">
        <button type="button" class="moxi-button moxi-small" data-act="table" aria-expanded=${String(table)}
          @click=${() => { this.agentPart = table ? null : "table"; }}>${SECTION_TABLE}</button></div>
        ${table ? html`<div class="under" data-part="agent-table"><div class="moxi-box">${this.#table(model.table)}</div></div>`
          : nothing}`}
    </div>`;
  }

  /** The width of one of the chart's words: measured on a canvas in the chart text's size,
   * 11px, and the face the page's font stack resolves to here. Where the page can't draw
   * on a canvas, a width that is wider than most faces': 0.7 of the size per character. */
  #textWidth = (text: string): number => {
    if (this.#measuring === undefined) this.#measuring = document.createElement("canvas").getContext("2d");
    const pen = this.#measuring;
    if (pen === null) return text.length * 11 * 0.7;
    pen.font = `11px ${getComputedStyle(this).fontFamily}`;
    return pen.measureText(text).width;
  };

  /** The opened session's chart: a bar per request above, the context it sent below. */
  #sessionChart(chart: SessionChart) {
    const S = chart.shape;
    const after = chart.end + S.gap;
    return html`<svg class="ch ses-ch" data-part="session-chart" role="img" aria-label=${chart.aria} width=${chart.width}
      height=${S.height} viewBox="0 0 ${chart.width} ${S.height}">${svg`
      <text x="0" y=${S.barTop + 5} data-part="top">${chart.top}</text>
      ${chart.ceiling === null ? nothing : svg`<text x="0" y=${chart.ceiling.y + 3.5} data-part="ceiling">${chart.ceiling.words}</text>`}
      <line class="gr" x1=${S.left} x2=${chart.end} y1=${S.barTop - 0.5} y2=${S.barTop - 0.5}></line>
      ${chart.turns.map((x) => svg`<line class="gr" data-mark="turn" x1=${x} x2=${x} y1=${S.barTop} y2=${S.barBase}></line>`)}
      ${chart.bars.map((bar) => svg`<rect class=${bar.dearest ? "bar now" : "bar"} data-n=${bar.n} x=${bar.x} y=${bar.y}
        width=${bar.width} height=${bar.height}></rect>`)}
      <line class="ax" x1=${S.left} x2=${chart.end} y1=${S.barBase + 0.5} y2=${S.barBase + 0.5}></line>
      <text x=${after} y=${S.barBase}>${BARS_NAME}</text>
      ${chart.window === null ? nothing : svg`<path class="dash" data-part="window" d=${chart.window.d}></path>
        <text x="0" y=${chart.window.y + 3.5}>${chart.window.words}</text><text x=${after} y=${chart.window.y + 3.5}>${WINDOW_NAME}</text>`}
      ${chart.marks.map((mark) => svg`<g data-mark=${mark.mark}><line class=${mark.warn ? "mk strong" : "mk"} x1=${S.left}
        x2=${chart.end} y1=${mark.y} y2=${mark.y}></line><text class=${mark.warn ? "strong" : nothing} x=${after}
        y=${mark.labelY + 3.5}>${mark.words}</text></g>`)}
      <path class="ln" data-part="context" d=${chart.line}></path>
      ${chart.crossing === null ? nothing : svg`<g data-part="crossing"><circle class=${chart.crossing.warn ? "cross strong" : "cross"}
        cx=${chart.crossing.x} cy=${chart.crossing.y} r="4"></circle><text class=${chart.crossing.warn ? "strong" : nothing}
        x=${chart.crossing.labelX} y=${chart.crossing.y - 8} text-anchor=${chart.crossing.anchor}>${chart.crossing.words}</text></g>`}
      ${chart.dot === null ? nothing : svg`<circle class="dot" cx=${chart.dot.x} cy=${chart.dot.y} r="3.5"></circle>
        <text class="v" data-part="last-context" x=${after} y=${chart.dot.y + 4}>${chart.dot.words}</text>`}
      <line class="ax" x1=${S.left} x2=${chart.end} y1=${S.contextBase + 0.5} y2=${S.contextBase + 0.5}></line>
      ${chart.compactions.map((mark) => svg`<g data-mark="compaction"><title>${mark.title}</title>
        <line class="dash" x1=${mark.x} x2=${mark.x} y1=${S.barTop} y2=${S.contextBase}></line>
        <text x=${mark.labelX} y=${S.contextTop - 8} text-anchor=${mark.anchor}>${mark.label}</text></g>`)}
      ${chart.labels.map((label) => svg`<text x=${label.x} y=${S.labels} text-anchor=${label.anchor}>${label.text}</text>`)}
      ${chart.hits.map((hit) => svg`<rect class="hit" data-n=${hit.n} x=${hit.x} y="0" width=${hit.width}
        height=${S.contextBase}><title>${hit.title}</title></rect>`)}`}</svg>`;
  }

  /** A section's name and its closed row: the answer, and the count that opens it, which
   * reads `Close` while it is open. */
  #head(key: "kinds" | "prices", label: string, closed: unknown, count: string, open: boolean, under: unknown = nothing) {
    const target = open ? NOTHING_OPEN : { piece: key } as Address;
    // Prices is its tab's own section and does not close; Token kinds opens and closes
    // on Overview.
    const toggle = key === "prices" && open ? nothing : html`<a class="t" data-part="count"
        href=${addressPath(target)} aria-expanded=${String(open)}
        @click=${(event: MouseEvent) => this.#follow(event, target)}>${open ? CLOSE : count}</a>`;
    const line = html`<div class="one"><span data-part="closed">${closed}</span>${toggle}</div>`;
    return html`<div class="gk">${label}</div>${key === "kinds" ? html`<div class="gl">${line}${under}</div>` : line}`;
  }

  /** An opened section whose read is still out. */
  #sectionReading(key: "kinds" | "prices", label: string, feed: Feed<unknown> | null) {
    const open = key === "prices" ? tabOf(this.#at) === "prices" : this.#at.piece === key;
    if (!open || feed === null || feed.value !== null || !feed.loading) return nothing;
    return html`<section class="grp is-open" data-group=${key}>
      <div class="gk">${label}</div>
      <div class="gl"><p class="none" data-part="reading">${READING}</p></div>
    </section>`;
  }

  /** Token kinds: the input read from cache and the dearest classes; opened, the four
   * classes with their tokens and cost, then what caching saved. */
  #kinds(model: Kinds | null, feed: Feed<unknown> | null) {
    if (model === null) return this.#sectionReading("kinds", KINDS_LABEL, feed);
    const open = this.#at.piece === "kinds";
    const closed = html`${model.lead ?? nothing}${model.lead !== null && model.dearest !== null ? " " : nothing}${
      model.dearest === null ? nothing : html`<span class="d">${model.lead === null ? "" : "· "}${model.dearest}</span>`}`;
    return html`<section class=${open ? "grp is-open" : "grp"} data-group="kinds">
      ${this.#head("kinds", model.label, closed, model.count, open, open ? html`<div class="rows" data-part="rows">${model.rows.map((row) => html`<div class="tr2" data-row=${row.key}>
          <span class="nm">${row.name}${row.note === null ? nothing : html` <span class="d">· ${row.note}</span>`}</span>
          <span class="n d">${row.tokens}</span><span class="n" title=${row.why ?? nothing}>${row.cost}</span></div>`)}
        ${model.saving === null ? nothing : html`<p data-part="saving">${model.saving}</p>`}
      </div>` : nothing)}
    </section>`;
  }

  #togglePart(key: PricesPart): void {
    const next = this.pricesPart === key ? null : key;
    this.#closePart();
    this.pricesPart = next;
  }

  /** Closes what is open under the price table, and its search. */
  #closePart(): void {
    this.#cancelSearch();
    this.#search?.close();
    this.#search = null;
    this.#searched = "";
    this.searchText = "";
    this.pricesPart = null;
  }

  /** `Find a model`: a search of the whole model table, its matches as the details' table. */
  #find() {
    const type = (event: Event) => {
      const text = (event.target as HTMLInputElement).value.trim();
      this.searchText = text;
      // The page root counts the search as out from the keystroke, so a press waits for its
      // matches.
      this.#cancelSearch();
      this.#cancelSearch = readLater(() => {
        if (text === this.#searched) return;
        this.#searched = text;
        this.#search?.close();
        this.#search = null;
        let read: Promise<void> | undefined;
        if (text.length >= SEARCH_MIN) {
          const path = searchPath(text);
          this.#search = new Feed<Prices>(() => api("usage", path), parsePrices, () => this.requestUpdate());
          read = this.#search.refresh();
        }
        this.requestUpdate();
        return read;
      }, SEARCH_MS);
    };
    const feed = this.#search;
    const found = feed?.value ?? null;
    return html`<div class="under" data-part="find">
      <label class="find">${FIND} <input type="search" aria-label=${FIND} .value=${this.searchText} @input=${type}></label>
      ${feed === null ? nothing
        : found === null ? html`<p class="d">${feed.loading ? READING : `The model table can't be read: ${feed.refused ?? feed.failure?.why}.`}</p>`
        : found.models.length === 0 ? html`<p class="d" data-part="no-match">No model matches.</p>`
        : html`${this.#rateTable(found)}${found.matched > found.models.length
          ? html`<p class="d" data-part="more">${(found.matched - found.models.length).toLocaleString("en-US")} more</p>` : nothing}`}
    </div>`;
  }

  #billOf(report: Report<TermsRow, TermsTotal>) {
    const lines = reconcileLines(report);
    return html`<div class="under" data-part="bill">
      <div class="moxi-box"><div class="scroll"><table class="moxi-table bill" data-part="bill-lines">
        <thead><tr><th>Model</th><th>Priced by</th>${TERM_CLASSES.map(([, label]) => html`<th class="moxi-num">${label}</th>`)}<th
          class="moxi-num">Est. cost</th></tr></thead>
        <tbody>${lines.map((line) => html`<tr data-line=${line.kind} data-model=${line.model}>
          <td>${line.model}</td><td class="wrap">${line.pricedBy}</td>
          ${line.cells.map((cell) => html`<td class="moxi-num" data-class=${cell.cls} title=${cell.title}>${cell.text}</td>`)}
          <td class="moxi-num" data-cost=${line.cost === null ? "" : String(line.cost)}>${line.cost === null ? "no price" : fmtCost(line.cost)}${
            this.#notWhole(line.flags.join("; "))}</td>
        </tr>`)}</tbody>
      </table></div></div>
      <p>The terms on each line add up to its cost. Point at a figure for its tokens times its price.</p>
    </div>`;
  }

  /** `Details`: each listed model's prices with where they came from, its window, tiers
   * and period; your `[[model]]` rows, the table's layers and the rows it skipped. */
  #details(prices: Prices | null, report: Report<TermsRow, TermsTotal> | null) {
    if (prices === null || report === null) return nothing;
    const left = pricesLeft(report);
    return html`<div class="under" data-part="details">
      ${prices.models.length ? this.#rateTable(prices) : nothing}
      ${left ? html`<p>${left.toLocaleString("en-US")} more models of the range aren't listed; find one by name.</p>` : nothing}
      <p class="sub">Your [[model]] rows</p>
      ${prices.overrides.length ? html`<ul data-part="overrides">${prices.overrides.map((row) => html`<li>${overrideLine(row)}</li>`)}</ul>`
        : html`<p>None: every price comes from the model table.</p>`}
      <p data-part="layers">${layerLine(prices)}${prices.layers.length > 1
        ? `; layers ${prices.layers.map((layer) => `${layer.layer} ${layer.rows.toLocaleString("en-US")} rows${layer.date ? ` of ${layer.date}` : ""}`).join(", ")}`
        : ""}</p>
      ${prices.problems.map((problem) => html`<p data-part="skipped">skipped: ${problem}</p>`)}
    </div>`;
  }

  /** The models' rates in full: each price, marked where a provider default or your
   * config gave it, the window, tiers, period and source. */
  #rateTable(prices: Prices) {
    return html`<div class="moxi-box"><div class="scroll"><table class="moxi-table bill" data-part="rate-lines">
      <thead><tr><th>Model</th>${RATE_FIELDS.map(([, label]) => html`<th class="moxi-num">${label}</th>`)}
        <th class="moxi-num">Window</th><th>Tiers</th><th>Period</th><th>Where from</th></tr></thead>
      <tbody>${prices.models.map(rateLine).map((line) => html`
        <tr data-rate=${line.model} data-provider=${line.provider ?? ""}>
          <td>${line.model}${line.provider ? html`<div class="d">${line.provider}</div>` : nothing}
            ${line.known ? nothing : html`<div class="d">not in the model table</div>`}</td>
          ${line.cells.map((cell) => html`<td class="moxi-num">${cell.text}${cell.mark ? html`<div class="d">${cell.mark}</div>`
            : nothing}</td>`)}
          <td class="moxi-num">${line.window}</td>
          <td class="wrap">${line.tiers.map((tier) => html`<div>${tier}</div>`)}</td>
          <td>${line.period}</td>
          <td class="wrap">${line.from}</td>
        </tr>`)}</tbody>
    </table></div></div>`;
  }

  /** A row or folder of a section: sets its filter and opens Sessions. */
  #filterTo(event: MouseEvent, patch: Partial<PageState>): void {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    holdState(patch);
    this.open(SESSIONS);
  }

  #nothing(block: Nothing) {
    return html`<div class="nothing" data-part="nothing" data-state=${block.state}>
      <p class="quietline">${block.title}</p>
      <div class="first">
        <p>${block.text}</p>
        ${block.act === null || !actsHere() ? nothing : html`<p><button type="button" class="act x"
          @click=${() => { void this.#askPass(); }}>${block.act}</button></p>`}
        ${block.running === null ? nothing : html`<p data-part="running">${block.running}</p>`}
        ${block.command === null ? nothing : html`<p><code>${block.command}</code><button type="button" class="act x"
          @click=${() => { void this.#copy(block.command as string); }}>${this.copied ? COPIED : COPY}</button></p>`}
      </div>
    </div>`;
  }

  /** The reads that failed, a failure notice for each cause with the reads' names folded
   * under it, then the dim lines. */
  #lines(lines: FootLine[], failures: FailedReads[]) {
    return html`<div class="lines" data-part="lines">${failures.map((one) => html`<moxi-ui-notice kind="failure"
        data-notice=${one.key} summary=${one.summary} cause=${one.cause} more=${one.more ?? nothing}>${
        one.more === null ? nothing : html`<ul slot="detail">${one.reads.map((read) =>
          html`<li data-read=${read.key}>${read.what}</li>`)}</ul>`}</moxi-ui-notice>`)}${lines.map((line) =>
      html`<p data-line=${line.key}>${line.text}</p>`)}</div>`;
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, UsagePage);
