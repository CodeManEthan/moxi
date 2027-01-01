// <moxi-rounds-page route="...">: rounds' page. Top to bottom:
//
// - Right now: what waits on the operator, what is stuck and what is running.
//   `Go through in order` walks the asks in that list's order, switches aside.
// - `Last acted on`: the ten builds with the newest recorded act, each a card that opens
//   its build's current step under it, with its stage's steps as tabs. `Show its round`
//   opens that round in place.
// - The rounds: one sentence, Expand all, Collapse all and the project picker, then a row
//   of boxes for each round with a build left. Its dependency path opens in place, and
//   its header line ends in ui's pin of the round (`boxes.ts`). Under the path, the
//   round's bar of time with the longest thing named, then each build's time
//   on a click (`times.ts`). Beside the controls, `How long does a build usually take?`
//   opens the box of usual times above the rows. The address `usual` opens that box,
//   `usual/<project>` with the picker on that project, and `times/<project>/<slug>` a
//   round with each build's time shown.
//   Rounds with nothing left share two lines. The closed rounds stay in one fold.
// - The foot: when it was read, the parked questions, and what an address named that is
//   no longer open.
//
// A build's caret opens its record in a popover. The page replaces its address with the
// open record's address, so Back leaves the page. At 720 px and under, the path becomes
// a list and the records open as read-only sheets.
//
// At the desk the operator acts from an item's popover: an answer goes into the tray,
// `Your answers` (`tray.ts`), kept in the browser's storage, and `Send` posts the tray to
// `/api/answers`; the popover and the tray's row then show each receipt. The tray is the
// document's one (`sharedTray`), shared with every `answers` block, and its rows are drawn
// with the blocks' code (`tray-view.ts`). A step of a
// stage with an open build offers `Drop this build…`, behind a confirm read from
// `/api/drop`, posted to `/api/drop/build`. The foot's parked questions open their list.
// Nothing acts at phone width.
//
// It reads `/api/rounds`, then follows the topic `rounds`, and reads the route again when
// its tab is shown again. A record is read from `/api/record` when it opens, and again
// when its round's `rev` changes while it is open; a sent own-words answer's question is
// read again when its round's `rev` changes, and a sent correction finds the ruling that
// supersedes the one it corrects from the corrected ruling's record. A round card's newest
// rulings each open that ruling's view, which offers its correction. With turns
// installed it reads turns' sessions for each build worker's live state. With sessions
// installed, recorded workers and build starts link to the Sessions page. With comms
// installed, a round name prefers the live session holding its lead's name.
// It reads `/api/agents` once, and again when the To picker opens: the agents comms
// knows, and whether the page server sends through comms at all.

import { css, html, LitElement, nothing } from "lit";
import type { TemplateResult } from "lit";
import { api, duration, installed, kitStyles, navigate, setAddress, subscribe, times } from "/m/ui/client.js";
import type { PopoverClose, PopoverElement } from "/m/ui/client.js";

import { failureWhy, Feed, parseBoard, readRecord } from "./feed.ts";
import { attributes, smallRail, StripFit } from "./lines.ts";
import type { Board, Cell, Doing, Line, Recent, RecordRead, RecordValue, Round } from "./feed.ts";
import {
  addressRoute, arrange, AT_DESK, CANT_READ, cardView, CLOSED_FOLD,
  closedFoldText, closedWords, EMPTY_HEAD, EMPTY_TEXT, footWords, holdLines, holdOf, isOpenNow,
  itemAddress, itemsOf, itemView, landedUsage, landedWords, roundLanded, stageLanded, usageSection,
  markAttributes, markKey, noLongerOpen,
  parseAddress, parseMarkKey, PASSAGE_LINES, PHONE_PX, POP_WIDE, POP_WIDTH,
  popoverWidth,
  lineWorker, READ_PASSAGE, READING, READING_AFTER_MS, readingWords, recentMotion, recordQuery, roundSession, rulingQuery,
  sheetQuestions, SHOW_LINE,
  slugOf, stateWords, stepCell, stepHead, stepName, stepSections, STRIP_CAPTION, STRIP_EMPTY, STRIP_HEAD, stripCard, stripKey,
  stripStep, stripTabs, walkFoot,
  walkStep, liveMotion, sessionRoute, sessionWords, switchesOf, dropLines, dropReceipt, hasOpenBuild, leadFromProject, leadOf, PARKED_HEAD, parkedGroups, parkedWords, parkingWords,
  preparedView, RECOMMENDED,
} from "./model.ts";
import type { Address, Context, DropFacts, Held, Item, ItemView, Lengths, LiveSession, Piece,
  RosterSession, Section, ViewKind } from "./model.ts";
import {
  chipOf, correctionFound, draftOf, EACH, eachLeadWords, goesOnSend, isAnswerable, kindWords, messageWords,
  correctableRuling, leadsKnown, mintId, overCap, recipientWords, RULE_LINE, RULE_LINE_ALONE,
  sameRuling, sendable, sendNowWords, sendWords, sharedTray, Tray, trayKey,
} from "./tray.ts";
import type { Draft, Kind, Reach, Receipt, RulingOf, Store } from "./tray.ts";
import { receiptView, sentRow, trayRow } from "./tray-view.ts";
import { BOX_STYLES, roundsSection } from "./boxes.ts";
import type { BoxHands } from "./boxes.ts";
import { boardForProject, boxesOf, keepOrder, walkClosedWords, walkItems } from "./boxes-model.ts";
import { NOW_STYLES, nowView } from "./now.ts";
import type { NowHands } from "./now.ts";
import { SUBTITLE, summaryParts } from "./now-model.ts";
import type { Ask } from "./now-model.ts";
import { PATH_STYLES, roundPath } from "./path.ts";
import { roundSteps } from "./path-model.ts";
import { timeAddress } from "./time-model.ts";
import { roundTimes, TIME_STYLES, usualLink, usualSection } from "./times.ts";
import { sendDrafts } from "./answers-model.ts";
import type { TrayHost } from "./tray-view.ts";

const TAG = "moxi-rounds-page";
const MODULE = "rounds";
/** How often the ages are drawn again, in ms. */
const REDRAW_MS = 60_000;

const DONE: Cell = { state: "done", word: null, count: null, settled: true, here: false, step_state: "done", by: null,
                     who: null };

/** Where an open record hangs, including the button used on a Right now card. */
type Anchor = { kind: "board" }
  | { kind: "strip"; card: string } | { kind: "parked"; key: string }
  | { kind: "now"; key: string; control: "open" | "job" };

/** An item a popover answers, or a ruling whose view offers its correction. */
type ItemRef = { kind: ViewKind; holder: string; id: string };

/** What the open popover's answer form holds: the choice made (an option, accept or
 * reject, a done job), the words typed, the earlier ruling named as a
 * question's answer, and which box is open. */
interface Form {
  choice: { kind: Kind; chose: string | null } | null;
  text: string;
  /** The earlier ruling that answers a question, as typed: an `answered-by` draft. */
  ruling: string;
  /** `correct` while `Not what I said…`'s box is open, with the ruling it corrects. */
  correcting: string | null;
}

const EMPTY_FORM: Form = { choice: null, text: "", ruling: "", correcting: null };

/** The drop's confirm while it is open: its act id, minted when it opens, its facts and
 * the drop's receipt. */
interface DropState {
  round: string;
  stage: string;
  act: string;
  facts: DropFacts | null;
  why: string | null;
  receipt: Receipt | null;
  busy: boolean;
  /** Why the drop's post got no answer; `Drop again` posts it once more under its act id. */
  lost: string | null;
}

/** The browser's storage, or null where it can't be reached. */
function browserStore(): Store | null {
  try {
    return window.localStorage;
  } catch {
    return null;
  }
}

export class RoundsPage extends LitElement {
  static properties = { route: { type: String } };

  static styles = [kitStyles, NOW_STYLES, BOX_STYLES, PATH_STYLES, TIME_STYLES, css`
    :host { display: block; font: var(--moxi-font-size, 13px) var(--moxi-font-sans); color: var(--moxi-text);
            --moxi-rail-cell: 56px; position: relative; overflow-anchor: none; }
    button { font: inherit; color: inherit; }
    .link { background: none; border: 0; padding: 0; cursor: pointer; text-align: left; color: var(--moxi-accent); }
    .link:hover { text-decoration: underline; }
    :focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: 2px; }
    .dim { color: var(--moxi-text-dim); }
    .mono { font-family: var(--moxi-font-mono); font-size: 12px; }
    .strong { font-weight: 600; }
    .t-done { color: var(--moxi-state-done); }
    .t-failed { color: var(--moxi-state-failed); font-weight: 600; }
    .t-dim { color: var(--moxi-text-dim); }
    .t-strong { font-weight: 600; }
    .keeps { white-space: pre-line; }
    .stale { opacity: 0.55; }

    .waiting { display: flex; align-items: center; gap: 10px; padding: 10px 14px; border-radius: 8px;
               background: var(--moxi-state-yours-soft); margin-bottom: 20px; }
    .waiting.none { background: none; padding-left: 0; }
    .waiting .counts { flex: 1; }
    .waiting .n { font-weight: 600; }
    .noticebox { border: 1px solid var(--moxi-state-failed); border-radius: var(--moxi-radius-lg); padding: 9px 12px;
                 margin-bottom: 20px; display: flex; flex-direction: column; gap: 4px; }
    .noticebox h2 { color: var(--moxi-state-failed); }
    .noticerow, .stall { overflow-wrap: anywhere; }
    .stall { margin: 3px 0 7px 132px; color: var(--moxi-state-failed); }
    .onhold { margin: 3px 0 7px 132px; color: var(--moxi-text-dim); overflow-wrap: anywhere; }
    .sheet .onhold { margin-left: 0; }

    h2 { font-size: 15px; font-weight: 600; margin: 0; display: inline; }
    .strip { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 8px; }
    .phonehead { margin: 18px 0 4px; }
    .card { display: flex; flex-direction: column; justify-content: flex-start; text-align: left;
            border: 1px solid var(--moxi-border-strong); border-radius: var(--moxi-radius-lg); background: var(--moxi-bg-raised);
            padding: 7px 10px; cursor: pointer; min-width: 0; }
    .card[aria-expanded="true"] { border-color: var(--moxi-accent); box-shadow: 0 0 0 1px var(--moxi-accent); }
    .card .top, .card .bottom { display: flex; gap: 8px; align-items: center; }
    .card .top { align-items: flex-start; }
    .card .top .slug { flex: 1; min-width: 0; overflow-wrap: anywhere; }
    .card .top .age { white-space: nowrap; }
    /* The rail stands on the baseline of its state's first line, so in a row of cards the
       rails stand at one height wherever a state takes two lines. Beside the rail a state
       breaks only between its words; where a word of one card's state can't fit there,
       StripFit marks the row under and every state of the row takes a line of its own. */
    .card .bottom { margin-top: 3px; align-items: baseline; flex-wrap: wrap; row-gap: 2px; }
    .card .bottom moxi-ui-rail { flex: none; }
    .card .on { color: var(--moxi-text-dim); flex: 1 1 0; min-width: 0; overflow-wrap: normal; }
    .card.under .on { flex-basis: 100%; overflow-wrap: anywhere; }

    .head { display: flex; align-items: center; gap: 6px; margin-bottom: 6px; flex-wrap: wrap; }
    .head .count { color: var(--moxi-text-dim); margin-right: 14px; }
    .chip { background: none; border: 0; border-radius: 6px; padding: 4px 8px; cursor: pointer; color: var(--moxi-text-dim); }
    .chip[aria-pressed="true"] { background: var(--moxi-bg-sunken); color: var(--moxi-text); }
    .head .grow { flex: 1; }
    /* The project and To pickers and the popovers' fields: the kit's 36 px field with its
       strong edge; a text box keeps its own height. */
    select, .answer .ruling input { box-sizing: border-box; height: 36px; font: inherit; color: inherit;
             background: var(--moxi-bg-raised); border: 1px solid var(--moxi-border-strong);
             border-radius: var(--moxi-radius); padding: 0 8px; }

    .board > .inner { display: grid; grid-template-columns: minmax(0, 1fr); }
    .board > .inner > * { grid-column: 1 / -1; }
    .roundrecords { display: flex; flex-wrap: wrap; gap: 6px 12px; list-style: none; margin: 0; padding: 0; }
    .sheet moxi-ui-rail.tabs { box-sizing: border-box; max-width: 100%; overflow-x: auto;
                              padding-inline: 8px; margin-block-end: 8px; }
    .closed { display: flex; flex-wrap: wrap; gap: 4px 10px; align-items: center; padding: 4px 0; }
    .closed moxi-ui-rail { max-width: 100%; }
    .phone .closed moxi-ui-rail { display: none; }
    .closed .name { color: var(--moxi-text-dim); }
    .closedfold { margin-top: 18px; }
    .closedfold .foldin { grid-column: 1 / -1; }
    .nowsub { margin: var(--moxi-space-1) 0 0; }
    moxi-ui-notice[data-line="cant-read"] { margin-bottom: 20px; }

    .foot { margin-top: 24px; color: var(--moxi-text-dim); display: flex; flex-direction: column; gap: 2px; }

    .pop { --moxi-popover-width: ${POP_WIDTH}px; }
    .pop.wide { --moxi-popover-width: ${POP_WIDE}px; }
    .pop .phead { position: sticky; top: 0; background: var(--moxi-bg-raised); display: flex; gap: 10px;
                  align-items: flex-start; padding: 12px 14px 10px; border-bottom: 1px solid var(--moxi-border); }
    .pop .phead .titles { flex: 1; }
    .pop .title { font-size: 15px; font-weight: 600; }
    .pop .x { background: none; border: 0; cursor: pointer; font-size: 18px; line-height: 1; padding: 0 4px; }
    .pop .body { padding: 10px 14px 12px; display: flex; flex-direction: column; gap: 12px; }
    .pop .tabs { --moxi-rail-cell: 80px; }
    .sec h3 { font-size: 13px; font-weight: 600; margin: 0 0 4px; }
    .sec .row { margin: 2px 0; overflow-wrap: anywhere; }
    .sec .foldbtn, .linkish { background: none; border: 0; padding: 0; cursor: pointer; text-decoration: underline;
                              color: var(--moxi-text-dim); }
    .well { font-family: var(--moxi-font-mono); font-size: 12px; background: var(--moxi-bg-sunken);
            border-radius: 6px; padding: 7px 10px; margin-top: 4px; overflow-wrap: anywhere; }
    .question { font-size: 15px; font-weight: 600; }
    .option { display: flex; gap: 12px; border: 1px solid var(--moxi-border); border-radius: 6px; padding: 8px 10px;
              user-select: none; }
    .option .k { color: var(--moxi-text-dim); }
    .passage { white-space: pre-wrap; border-left: 2px solid var(--moxi-border); padding-left: 10px; }
    .passage.cut { display: -webkit-box; -webkit-line-clamp: ${PASSAGE_LINES}; -webkit-box-orient: vertical;
                   overflow: hidden; }
    .pfoot { border-top: 1px solid var(--moxi-border); padding: 10px 14px; display: flex; gap: 10px;
             align-items: center; flex-wrap: wrap; }
    .pfoot .grow { flex: 1; }
    .pfoot .answer { flex-basis: 100%; }

    .phone .recent { display: flex; flex-wrap: wrap; gap: 4px 8px; align-items: center; padding: 6px 2px; }
    .phone .recent .strong { overflow-wrap: anywhere; }
    .phone .recent .on { color: var(--moxi-text-dim); overflow-wrap: anywhere; }
    .phone .recent .usage { flex-basis: 100%; color: var(--moxi-text-dim); overflow-wrap: anywhere; }
    .sheet { position: fixed; left: 0; right: 0; bottom: 0; max-height: 78vh; overflow: auto; z-index: 10;
             background: var(--moxi-bg-raised); border-top: 1px solid var(--moxi-border-strong);
             border-radius: 12px 12px 0 0; padding: 14px 16px 24px;
             box-shadow: 0 -10px 30px var(--moxi-border-strong); }
    .sheet .sheetslug { font-size: 15px; }
    .sheet .x { float: right; background: none; border: 0; font-size: 18px; cursor: pointer; }

    /* The page's buttons are the kit's (moxi-button beside btn); a disabled one is faded. */
    .btn:disabled, .walkbtn:disabled { opacity: 0.5; cursor: default; }
    .acts { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; flex-basis: 100%; }
    .option.pick { cursor: pointer; background: none; text-align: left; width: 100%; font: inherit; color: inherit; }
    .option.pick[aria-pressed="true"] { border-color: var(--moxi-accent); box-shadow: 0 0 0 1px var(--moxi-accent); }
    .option .rec { margin-left: auto; color: var(--moxi-text-dim); font-size: 11px; white-space: nowrap; }
    textarea { font: inherit; color: inherit; background: var(--moxi-bg); border: 1px solid var(--moxi-border);
               border-radius: 6px; padding: 6px 8px; width: 100%; box-sizing: border-box; min-height: 54px; resize: vertical; }
    .answer .ruling { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; margin-top: 6px; }
    .answer .ruling input { min-width: 0; flex: 1 1 12em; }
    .receipt { flex-basis: 100%; display: flex; flex-direction: column; gap: 2px; overflow-wrap: anywhere; }
    .tray { border: 1px solid var(--moxi-border-strong); border-radius: var(--moxi-radius-lg); padding: 10px 14px; margin-bottom: 20px;
            display: flex; flex-direction: column; gap: 8px; }
    .tray .rule { color: var(--moxi-text-dim); }
    .tray .trow { border-top: 1px solid var(--moxi-border); padding-top: 8px; display: flex; flex-direction: column; gap: 3px; }
    .tray .trow .top { display: flex; gap: 8px; align-items: baseline; flex-wrap: wrap; }
    .tray .chipline { color: var(--moxi-text-dim); overflow-wrap: anywhere; }
    .tray .sendrow { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
    .parked { display: flex; flex-direction: column; gap: 4px; margin-top: 6px; color: var(--moxi-text); }
    .parked .ph { font-weight: 600; margin-top: 4px; }
    .parkedrow { text-align: left; }
    .confirm { border: 1px solid var(--moxi-border-strong); border-radius: 8px; padding: 10px 12px;
               display: flex; flex-direction: column; gap: 8px; }
  `];

  route = "";

  #feed: Feed<Board> | null = null;
  #stop: (() => void) | null = null;
  #stopSessions: (() => void) | null = null;
  #stopRoster: (() => void) | null = null;
  #sessions: LiveSession[] = [];
  #roster: RosterSession[] = [];
  #address: Address | null = null;
  #anchor: Anchor = { kind: "board" };
  /** The open record: its route, what was read, its round's `rev` then, and `#acts` when
   * its read began. */
  #record: { route: string; read: RecordRead | null; rev: string | null; seen: number } | null = null;
  /** Whether the open record answered `reading`, so it is read again once the board is whole. */
  #recordAgain = false;
  /** How many times a send answered the open item; a record read before the last of them
   * may not show that answer yet. */
  #acts = 0;
  #sequence: Item[] = [];
  #held: Held | null = null;
  #project: string | null = null;
  /** Rounds open in place, by name, until a reload or until the round leaves the board. */
  #openNames = new Set<string>();
  /** The open rounds whose each build's time is shown, by name, until a reload. */
  #eachTimes = new Set<string>();
  /** Whether the box of usual times is open, until a reload. */
  #usualOpen = false;
  /** Expand all pressed before the first whole board, with any rows closed since. */
  #expandWhenRead: { project: string | null; closed: Set<string> } | null = null;
  /** Row order while a round or a record is open; null sorts again. */
  #frozen: string[] | null = null;
  /** One element's distance from the window top, restored after a draw. */
  #pin: { target: Element | string; top: number } | null = null;
  /** A round to scroll to after the next draw, and whether focus moves to its row. */
  #revealRound: string | null = null;
  #moveFocus = false;
  /** The round address already scrolled to, so a later board does not scroll again. */
  #roundShown: string | null = null;
  /** Whether the all-done line's names are unfolded. */
  #showDone = false;
  #unfolded = new Set<string>();
  /** The lists of Right now unfolded past their first five, until the page is reloaded. */
  #nowUnfolded = new Set<string>();
  #showTurns = false;
  /** The switch of the open card already scrolled to. */
  #switchShown: string | null = null;
  #shown = new Set<string>();
  #notes: string[] = [];
  #slow = false;
  #phone = false;
  #stripFit = new StripFit();
  #media: MediaQueryList | null = null;
  #timers: number[] = [];
  /** Whether the popover just opened, so its anchor may be scrolled into room once. */
  #reveal = false;
  #tray: Tray = new Tray(null, "");
  #untray: (() => void) | null = null;
  #to = EACH;
  #agents: string[] | null = null;
  /** Whether comms is installed, as the page server finds it; null until it is read. */
  #comms: boolean | null = null;
  #agentsWhy: string | null = null;
  #sending = false;
  #sendNote: string | null = null;
  #form: Form = { ...EMPTY_FORM };
  #editing: string | null = null;
  #parkedOpen = false;
  #drop: DropState | null = null;
  /** Each sent own-words answer's and correction's feed value (`Feed.taken`) when its
   * record was last read. */
  #readAt = new Map<string, number>();
  /** Watches the board, to keep `--board-room` on its shown width. */
  #room: ResizeObserver | null = null;
  #roomOf: Element | null = null;

  connectedCallback(): void {
    super.connectedCallback();
    this.#media = window.matchMedia(`(max-width: ${PHONE_PX}px)`);
    this.#phone = this.#media.matches;
    this.#media.addEventListener("change", this.#onMedia);
    this.#tray = sharedTray(browserStore(), trayKey(location.origin));
    this.#untray = this.#tray.listen(() => this.requestUpdate());
    const feed = new Feed<Board>(() => api(MODULE, "api/rounds"), parseBoard, () => this.#onValue(feed));
    this.#feed = feed;
    void feed.refresh();
    // Beside the first read, not after it: the topic's count of the server's first
    // reading shows while the route still waits for the board.
    this.#stop = subscribe(MODULE, "rounds", (data) => feed.topic(data));
    if (installed("turns")) void this.#readSessions();
    if (installed("sessions") && installed("comms")) void this.#readRoster();
    void this.#readAgents();
    this.#timers.push(window.setTimeout(() => { this.#slow = true; this.requestUpdate(); }, READING_AFTER_MS),
                      window.setInterval(() => this.requestUpdate(), REDRAW_MS));
    document.addEventListener("visibilitychange", this.#onVisible);
    window.addEventListener("keydown", this.#onKey);
  }

  disconnectedCallback(): void {
    super.disconnectedCallback();
    this.#stripFit.stop();
    this.#feed?.close();
    this.#feed = null;
    this.#stop?.();
    this.#stopSessions?.();
    this.#stopRoster?.();
    this.#media?.removeEventListener("change", this.#onMedia);
    this.#timers.forEach((one) => { window.clearTimeout(one); window.clearInterval(one); });
    document.removeEventListener("visibilitychange", this.#onVisible);
    window.removeEventListener("keydown", this.#onKey);
    this.#untray?.();
    this.#untray = null;
    this.#room?.disconnect();
    this.#room = null;
    this.#roomOf = null;
  }

  protected willUpdate(changed: Map<PropertyKey, unknown>): void {
    this.#capturePin();
    if (changed.has("route")) {
      // The time parts' addresses open what a click opens, on the round's own address.
      const time = timeAddress(this.route);
      if (time?.kind === "usual") {
        this.#usualOpen = true;
        this.#project = time.project;
      }
      if (time?.kind === "times") this.#eachTimes.add(time.round);
      this.#address = time?.kind === "times" ? { kind: "round", round: time.round } : parseAddress(this.route);
      this.#anchor = { kind: "board" };
      this.#roundShown = null;
      if (this.#feed?.value) this.#openFromAddress(this.#feed.value);
    }
  }

  protected updated(): void {
    this.#stripFit.watch(this.renderRoot.querySelector<HTMLElement>(".strip"));
    this.#restorePin();
    this.#revealOpen();
    this.#place();
    this.#watchRoom();
  }

  /** Notes where the focused element sits, or the first row in view, unless the page is
   * at the top or a round is about to be scrolled to on purpose. */
  #capturePin(): void {
    if (this.#revealRound || window.scrollY === 0) {
      this.#pin = null;
      return;
    }
    const root = this.renderRoot as ShadowRoot;
    const inView = (el: Element): boolean => {
      const rect = el.getBoundingClientRect();
      return rect.bottom > 0 && rect.top < window.innerHeight;
    };
    const active = root.activeElement;
    const focused = active instanceof Element && inView(active) ? active : null;
    const element = focused ? focused.closest("[data-now], [data-card]") ?? focused
      : [...root.querySelectorAll("[data-round-row]")].find(inView);
    if (!element) {
      this.#pin = null;
      return;
    }
    const attr = ["data-now", "data-card", "data-round-row"].find((name) => element.hasAttribute(name));
    const key = attr && element.getAttribute(attr);
    const target = attr && key ? `[${attr}="${CSS.escape(key)}"]` : element;
    this.#pin = { target, top: element.getBoundingClientRect().top };
  }

  /** Scrolls by how far the pinned element moved, so a board that arrives does not shift
   * what is being read. At the top of the page there is nothing to correct. */
  #restorePin(): void {
    const pin = this.#pin;
    this.#pin = null;
    if (!pin || window.scrollY === 0) return;
    const element = typeof pin.target === "string" ? this.renderRoot.querySelector(pin.target) : pin.target;
    if (!element?.isConnected) return;
    const delta = element.getBoundingClientRect().top - pin.top;
    if (delta !== 0) window.scrollBy(0, delta);
  }

  /** Scrolls a round opened from an address or a link into view, and moves focus to it. */
  #revealOpen(): void {
    const name = this.#revealRound;
    if (!name) return;
    this.#revealRound = null;
    const focus = this.#moveFocus;
    this.#moveFocus = false;
    const row = (this.renderRoot as ShadowRoot).querySelector<HTMLElement>(`[data-round-row="${CSS.escape(name)}"]`);
    row?.scrollIntoView({ block: "center" });
    if (focus) row?.querySelector<HTMLElement>(".rowbtn")?.focus();
  }

  /** Keeps `--board-room` on the board's shown width, so a text that spans the grid
   * wraps inside the board however far the grid runs past it. */
  #watchRoom(): void {
    const board = (this.renderRoot as ShadowRoot).querySelector<HTMLElement>(".board");
    if (board === this.#roomOf) return;
    this.#room?.disconnect();
    this.#roomOf = board;
    if (board === null) return;
    const measure = () => {
      board.style.setProperty("--board-room", `${board.clientWidth}px`);
    };
    this.#room = new ResizeObserver(measure);
    this.#room.observe(board);
  }

  #onMedia = (): void => {
    this.#phone = this.#media?.matches ?? false;
    this.requestUpdate();
  };

  #onVisible = (): void => {
    if (document.visibilityState === "visible") void this.#feed?.refresh();
  };

  async #readSessions(): Promise<void> {
    const take = (data: unknown) => {
      const rows = (data as { sessions?: unknown } | null)?.sessions;
      this.#sessions = Array.isArray(rows)
        ? rows.filter((one) => typeof one?.harness === "string")
            .map((one): LiveSession => {
              const facts = typeof one.facts === "object" && one.facts !== null
                && typeof one.facts.turn_open === "boolean" ? { turn_open: one.facts.turn_open as boolean } : null;
              const agents = typeof one.agents === "object" && one.agents !== null && Array.isArray(one.agents.entries)
                && typeof one.agents.complete === "boolean" ? {
                  complete: one.agents.complete as boolean,
                  entries: one.agents.entries.filter((agent: unknown) => typeof (agent as any)?.id === "string")
                    .map((agent: any) => ({ id: agent.id as string,
                      kind: typeof agent.kind === "string" ? agent.kind : "",
                      state: typeof agent.state === "string" ? agent.state : "",
                      final: typeof agent.final === "boolean" ? agent.final : null })),
                } : null;
              return { harness: one.harness as string,
                session_id: typeof one.session_id === "string" ? one.session_id : null,
                facts, agents, read_error: typeof one.read_error === "string" ? one.read_error : null };
            })
        : [];
      this.requestUpdate();
    };
    const answer = await api("turns", "api/sessions");
    if (answer.status === 200) take(answer.data);
    if (this.isConnected) this.#stopSessions = subscribe("turns", "sessions", take);
  }

  async #readRoster(): Promise<void> {
    const take = (data: unknown) => {
      const value = data as { state?: unknown; rows?: unknown } | null;
      this.#roster = value?.state === "up" && Array.isArray(value.rows) ? value.rows
        .filter((one) => typeof one?.qualified === "string")
        .map((one): RosterSession => ({ qualified: one.qualified as string, live: one.live === true,
          harness: typeof one.harness === "string" ? one.harness : null,
          session: typeof one.session_id === "string" ? one.session_id : null })) : [];
      this.requestUpdate();
    };
    const answer = await api("comms", "api/roster");
    if (answer.status === 200) take(answer.data);
    if (this.isConnected) this.#stopRoster = subscribe("comms", "roster", take);
  }

  // --- what is open ------------------------------------------------------------------------

  #onValue(feed: Feed<Board>): void {
    const value = feed.value;
    if (value !== null && this.#recordAgain && feed.reading === null && this.#address) {
      this.#recordAgain = false;
      void this.#readRecord(this.#address);
    }
    if (value !== null) {
      if (this.#expandWhenRead !== null && feed.reading === null && value.state === "up") {
        const { project, closed } = this.#expandWhenRead;
        this.#expandWhenRead = null;
        for (const row of boxesOf(boardForProject(value, project), this.#openNames).rows) {
          if (!closed.has(row.name)) this.#openNames.add(row.name);
        }
      }
      this.#openFromAddress(value);
      const round = this.#record && this.#address ? this.#roundOf(this.#address, value) : null;
      if (round && this.#record && this.#record.rev !== null && round.rev !== this.#record.rev) {
        void this.#readRecord(this.#address!);
      }
      void this.#readFound(feed.taken);
    }
    this.requestUpdate();
  }

  /** Reads again, for each sent own-words answer and correction, at each new board value
   * the feed takes (`taken`), the record its row reads from: the question's, so the row
   * reads recorded once the agent's ruling appears; for a correction the corrected
   * ruling's, which gives the newest ruling that replaces it. Not a round's `rev`: a
   * project's ruling is in no round, and a closed round has no rev. Not the board's
   * `read_at`: two gathers in one second share it. The page server publishes a value only
   * when it changed, so each one taken is a change somewhere. */
  async #readFound(taken: number): Promise<void> {
    const sent = this.#tray.sent.filter((one) => (one.kind === "words" || one.kind === "correct")
      && one.receipt?.message?.id);
    for (const draft of sent) {
      if (this.#readAt.get(draft.act) === taken) continue;
      this.#readAt.set(draft.act, taken);
      const route = draft.kind === "words" ? recordQuery({ kind: "question", holder: draft.holder, id: draft.item })!
        : rulingQuery(draft.holder, draft.item);
      const read = await readRecord(() => api(MODULE, route));
      if (read.kind !== "record") continue;
      if (draft.kind === "words") this.#takeFound(draft.holder, draft.item, read.record);
      else this.#takeCorrection(draft.act, correctionFound(draft, read.record));
    }
  }

  /** Puts on a sent correction the ruling that replaces the one it corrects. One found
   * stays when a later read finds none. */
  #takeCorrection(act: string, found: RulingOf | null): void {
    const draft = this.#tray.sent.find((one) => one.act === act);
    if (!draft || found === null || sameRuling(draft.found, found)) return;
    this.#tray.setFound(act, found);
    this.requestUpdate();
  }

  /** Puts the ruling a question's record holds on its sent own-words drafts. */
  #takeFound(holder: string, item: string, record: RecordValue): void {
    const ruling = record.ruling ?? null;
    const sent = this.#tray.sent.filter((one) => one.kind === "words" && one.holder === holder && one.item === item);
    let changed = false;
    for (const one of sent) {
      if (ruling && record.item?.state !== "parked" && one.found?.id !== ruling.id) {
        this.#tray.setFound(one.act, ruling);
        changed = true;
      }
    }
    if (changed) this.requestUpdate();
  }

  /** Whether the tray holds a draft or a receipt of the item an address names, so its
   * popover stays open after the item stops waiting. */
  #trayHolds(address: Address): boolean {
    const item = this.#itemOf(address);
    return item !== null && this.#tray.of(item.holder, item.id) !== null;
  }

  #itemOf(address: Address | null): ItemRef | null {
    if (address === null) return null;
    if (address.kind === "walk") return address.item;
    return "id" in address ? address : null;
  }

  /** The open round an address is on, if any. */
  #roundOf(address: Address, value: Board): Round | null {
    const name = address.kind === "round" ? address.round : this.#hungRound(address);
    return value.rounds.find((one) => one.name === name) ?? null;
  }

  /** Opens what the address names once the board is read; an address that names
   * nothing open now opens nothing, and the foot says so. */
  #openFromAddress(value: Board): void {
    let address = this.#address;
    if (address === null) return;
    if (!isOpenNow(address, value) && !this.#trayHolds(address)) {
      this.#notes = [address.kind === "walk" ? walkClosedWords(value) : noLongerOpen(address)];
      this.#close({ focus: false });
      return;
    }
    if (address.kind === "round") {
      const name = address.round;
      const round = value.rounds.find((one) => one.name === name);
      const unreadable = value.unreadable.some((one) => one.name === name);
      if (!round && !unreadable && value.closed.some((one) => one.name === name)) {
        // A closed round's link opens its card.
        this.#address = { kind: "card", round: name };
        setAddress(MODULE, addressRoute(this.#address));
        address = this.#address;
      } else if (round || unreadable) {
        if (round) this.#openNames.add(name);
        if (this.#roundShown !== name) {
          const project = round?.project ?? name.split("/")[0];
          if (this.#project && project !== this.#project) this.#project = null;
          this.#roundShown = name;
          this.#revealRound = name;
          this.#moveFocus = true;
        }
        this.#record = null;
        return;
      }
    }
    if (address.kind === "walk") {
      // The walk keeps its items while it is open, so an item answered stays its place.
      // Switches stay out of it: they have no answer, and open the card instead.
      const item = address.item;
      if (item === null || !this.#sequence.some((one) => one.kind === item.kind && one.holder === item.holder
                                                       && one.id === item.id)) {
        this.#sequence = walkItems(value);
      }
      if (address.item === null) {
        this.#address = { kind: "walk", item: itemAddress(this.#sequence[0]) };
        setAddress(MODULE, addressRoute(this.#address));
      }
    }
    // A card, step or item of a round on the board opens that round, so its anchor stays.
    const hung = this.#address ? this.#hungRound(this.#address) : null;
    if (hung && value.rounds.some((one) => one.name === hung)) this.#openNames.add(hung);
    if (this.#held === null) this.#held = holdOf(arrange(value));
    const route = this.#recordRoute(this.#address!);
    if (route !== null && this.#record?.route !== route) void this.#readRecord(this.#address!);
    this.#reveal = true;
  }

  #recordRoute(address: Address): string | null {
    return address.kind === "walk" ? (address.item ? recordQuery(address.item) : null) : recordQuery(address);
  }

  async #readRecord(address: Address): Promise<void> {
    const route = this.#recordRoute(address);
    if (route === null) return;
    const rev = this.#feed?.value ? this.#roundOf(address, this.#feed.value)?.rev ?? null : null;
    const seen = this.#acts;
    const before = this.#record?.route === route ? this.#record : null;
    this.#record = { route, read: before?.read ?? null, rev, seen: before?.seen ?? seen };
    const read = await readRecord(() => api(MODULE, route));
    // A read begun before a later one that has landed already is older than what shows.
    if (this.#record?.route !== route || (this.#record.read !== null && this.#record.seen > seen)) return;
    if (read.kind === "reading") {
      // The server reads its first board: what was asked stays, and is read once it is whole.
      this.#recordAgain = true;
      this.requestUpdate();
      return;
    }
    if (read.kind === "gone" && this.#record?.read?.kind === "record" && this.#trayHolds(address)) {
      // An item answered from the page keeps its popover, on the record it had, for the receipt.
      this.#record = { ...this.#record, rev };
      return;
    }
    if (read.kind === "record" && read.record.what === "question" && read.record.item) {
      this.#takeFound(read.record.item.holder ?? "", read.record.item.id, read.record);
    }
    if (read.kind === "gone") {
      this.#notes = [noLongerOpen(address)];
      this.#close({ focus: false });
      return;
    }
    this.#record = { route, read, rev, seen };
    this.requestUpdate();
  }

  /** Opens `address`; with `sequence`, the items the popover's arrows move through. */
  #open(address: Address, { anchor = { kind: "board" } as Anchor, sequence = [] as Item[] } = {}): void {
    const value = this.#feed?.value;
    if (!value) {
      // Pressed in the first rows: kept, and opened once the board is whole.
      if (!this.#feed?.soFar) return;
      this.#notes = [];
      this.#address = address;
      this.#anchor = anchor;
      if (address.kind !== "walk") this.#sequence = sequence;
      setAddress(MODULE, addressRoute(address));
      this.requestUpdate();
      return;
    }
    this.#notes = [];
    this.#address = address;
    this.#anchor = anchor;
    if (address.kind !== "walk") this.#sequence = sequence;
    this.#shown.clear();
    this.#form = { ...EMPTY_FORM };
    this.#drop = null;
    if (this.#held === null) this.#held = holdOf(arrange(value));
    setAddress(MODULE, addressRoute(address));
    this.#openFromAddress(value);
    this.requestUpdate();
  }

  /** The round a card, a step or an item belongs to. A round address names none. */
  #hungRound(address: Address): string | null {
    if (address.kind === "round" || address.kind === "key") return null;
    if (address.kind === "walk") return address.item?.holder ?? null;
    if (address.kind === "card" || address.kind === "switch" || address.kind === "step") return address.round;
    return address.holder;
  }

  /** The open round a card or record hangs from, so closing it returns there. */
  #roundBehind(address: Address, value: Board): string | null {
    if (address.kind === "walk" || address.kind === "round") return null;
    const name = this.#hungRound(address);
    if (!name || !this.#openNames.has(name) || !value.rounds.some((one) => one.name === name)) return null;
    return name;
  }

  #close({ focus = true } = {}): void {
    const was = this.#address;
    const anchor = this.#anchor;
    const value = this.#feed?.value ?? null;
    const back = was && value ? this.#roundBehind(was, value) : null;
    this.#record = null;
    this.#sequence = [];
    this.#form = { ...EMPTY_FORM };
    this.#drop = null;
    if (back) {
      this.#address = { kind: "round", round: back };
      this.#anchor = { kind: "board" };
      this.#roundShown = back;
      setAddress(MODULE, addressRoute(this.#address));
      this.requestUpdate();
      if (focus && was) {
        void this.updateComplete.then(() => (this.#anchorOf(was, anchor) as HTMLElement | null)?.focus());
      }
      return;
    }
    this.#address = null;
    this.#held = null;
    this.#anchor = { kind: "board" };
    setAddress(MODULE, "");
    this.requestUpdate();
    if (focus && was) void this.updateComplete.then(() => (this.#anchorOf(was, anchor) as HTMLElement | null)?.focus());
  }

  #onKey = (event: KeyboardEvent): void => {
    if (this.#address === null || event.ctrlKey || event.metaKey || event.altKey) return;
    if (this.#phone && event.key === "Escape" && this.renderRoot.querySelector(".sheet")) {
      event.preventDefault();
      this.#close();
      return;
    }
    const target = event.composedPath()[0] as HTMLElement | undefined;
    if (target && ["INPUT", "SELECT", "TEXTAREA"].includes(target.tagName)) return;
    if (this.#answering() && this.#onAnswerKey(event, target)) return;
    if (this.#sequence.length > 1) {
      if (event.key === "ArrowRight" || event.key === "j") this.#walk(1);
      else if (event.key === "ArrowLeft" || event.key === "k") this.#walk(-1);
    }
  };

  /** Escape closes the drop's confirm when it is open, else the popover; a press outside
   * the popover leaves it open, since another control's press opens that one in its place. */
  #onPopClose(event: CustomEvent<PopoverClose>): void {
    if (event.detail?.reason !== "escape") return;
    if (this.#drop !== null) {
      this.#drop = null;
      this.requestUpdate();
    } else {
      this.#close();
    }
  }

  #walk(step: number): void {
    const at = this.#sequenceAt();
    if (at === -1) return;
    const next = walkStep(at, step, this.#sequence.length);
    if (next === at) return;
    const item = itemAddress(this.#sequence[next]);
    this.#open(this.#address?.kind === "walk" ? { kind: "walk", item } : item,
               { anchor: this.#anchor, sequence: this.#sequence });
  }

  #sequenceAt(): number {
    const address = this.#address;
    const item = address?.kind === "walk" ? address.item : address && "id" in address ? address : null;
    if (!item) return -1;
    return this.#sequence.findIndex((one) => one.kind === item.kind && one.holder === item.holder && one.id === item.id);
  }

  /** The rounds' names in the order the board draws them. */
  #order(value: Board): string[] {
    return arrange(value, this.#held).flatMap((view) => view.rounds.map((one) => one.name));
  }

  #toggle(address: Address, options: { anchor?: Anchor; sequence?: Item[] } = {}): void {
    if (this.#address && this.#anchor.kind === (options.anchor?.kind ?? "board")
        && addressRoute(this.#address) === addressRoute(address)) this.#close();
    else this.#open(address, options);
  }

  // --- placing the popover -----------------------------------------------------------------

  /** The element an open address hangs from. */
  #anchorOf(address: Address, origin = this.#anchor): Element | null {
    const root = this.renderRoot as ShadowRoot;
    const esc = (text: string) => CSS.escape(text);
    if (origin.kind === "strip") return root.querySelector(`[data-card="${CSS.escape(origin.card)}"]`);
    if (origin.kind === "parked") return root.querySelector(`[data-parked="${CSS.escape(origin.key)}"]`);
    if (origin.kind === "now") {
      const card = root.querySelector(`[data-now="${CSS.escape(origin.key)}"]`);
      if (card) return card.querySelector(origin.control === "job" ? "[data-also-job]" : "button.btn") ?? card;
    }
    const value = this.#feed?.value;
    if (!value) return null;
    const row = (name: string) => root.querySelector(`[data-round-row="${esc(name)}"]`);
    const door = (name: string) => row(name)?.querySelector("[data-card-for]")
      ?? root.querySelector(`[data-name="${esc(name)}"]`);
    if (address.kind === "round") return row(address.round)?.querySelector(".rowbtn") ?? null;
    if (address.kind === "card") return door(address.round);
    if (address.kind === "switch") {
      return door(address.round)
        ?? root.querySelector(`[data-now="${esc(`ask:switch:${address.round}:${address.switch}`)}"]`)
        ?? root.querySelector(".nowasks");
    }
    if (address.kind === "ruling") return door(address.holder) ?? root.querySelector(".nowasks");
    if (address.kind === "step") {
      const openRow = row(address.round);
      if (address.stage) {
        const record = openRow?.querySelector(`[data-path-stage="${esc(address.stage)}"] .path-record`);
        const recent = value.recent.find((one) => one.round === address.round && one.stage === address.stage);
        if (record) return record;
        if (recent) return root.querySelector(`[data-card="${esc(stripKey(recent))}"]`) ?? door(address.round);
      }
      return (address.column === "design" ? openRow?.querySelector("[data-path-design]") : null)
        ?? door(address.round);
    }
    const item = this.#itemOf(address);
    if (!item) return root.querySelector(".nowasks");
    const card = root.querySelector(`[data-now="${esc(`ask:${item.kind}:${item.holder}:${item.id}`)}"]`);
    return card?.querySelector("button.btn") ?? card ?? door(item.holder) ?? root.querySelector(".nowasks");
  }

  /** Hangs the open popover from its anchor, and scrolls its anchor into room once its
   * record is in. */
  #place(): void {
    const root = this.renderRoot as ShadowRoot;
    const pop = root.querySelector<PopoverElement>("moxi-ui-popover.pop");
    if (pop && this.#address) {
      const anchor = this.#anchorOf(this.#address);
      const row = anchor?.closest(".path-node, .doorhead, .line, .nowcard, .nowasks, .card, .head, .parkedrow, .roundrow") ?? null;
      pop.anchor = anchor;
      pop.line = row;
      if (this.#reveal && anchor && row && this.#record?.read !== null) {
        // Once the record is in and the popover has its height: scroll a path box or a card
        // near the window's foot up, so the popover opens under it rather than beside it.
        this.#reveal = false;
        pop.reveal();
      }
    }
    const at = this.#address?.kind === "switch" ? `${this.#address.round}:${this.#address.switch}` : null;
    const marked = at === null ? null : root.querySelector("[data-switch-marked]");
    if (at !== this.#switchShown && (at === null || marked)) {
      this.#switchShown = at;
      marked?.scrollIntoView({ block: "nearest" });
    }
  }

  // --- drawing -----------------------------------------------------------------------------

  render(): TemplateResult | typeof nothing {
    const feed = this.#feed;
    if (feed?.gone) return nothing;
    return html`<div class="moxi-page">${this.#state(feed)}</div>`;
  }

  /** The header, then the page in the state its feed is in. The title stands in every
   * state; the summary line once a board, or part of one, is read. */
  #state(feed: Feed<Board> | null): TemplateResult {
    const value = feed?.value ?? null;
    if (!feed || value === null) {
      if (feed?.failure) return html`${this.#header(null)}${this.#cantRead(feed.failure.why)}`;
      if (feed?.reading) {
        const soFar = parseBoard(feed.soFar);
        return html`${this.#header(soFar, { reading: true })}${this.#soFar(feed, soFar)}`;
      }
      return html`${this.#header(null)}${this.#slow ? html`<p class="dim" data-line="reading">${READING}</p>` : nothing}`;
    }
    if (value.state === "error") return html`${this.#header(null)}${this.#cantRead(value.detail ?? "")}${this.#foot(value)}`;
    return html`${this.#header(value)}${this.#phone ? this.#phoneView(value) : this.#desk(value)}`;
  }

  /** The title, the summary line of the picked project's counts and the sentence on what a
   * round is. */
  #header(value: Board | null, { reading = false } = {}): TemplateResult {
    const parts = value === null ? [] : summaryParts(boardForProject(value, this.#project), reading);
    return html`<header class="moxi-header"><div><h1 class="moxi-title">Rounds</h1>
      ${parts.length ? html`<p class="moxi-summary" data-line="summary">${parts.map((one, at) =>
        html`${at > 0 ? " · " : ""}<b>${one.n}</b> ${one.words}`)}</p>` : nothing}
      <p class="dim nowsub">${SUBTITLE}</p></div></header>`;
  }

  /** The failure notice of a board that can't be read: today's words, its cause under them. */
  #cantRead(why: string): TemplateResult {
    return html`<moxi-ui-notice kind="failure" data-line="cant-read" summary=${CANT_READ}
      cause=${why || nothing}></moxi-ui-notice>`;
  }

  /** The reading line while the server reads its first board, and on the desk under it
   * what it has read so far: what waits on the operator, the queue notices and the rows
   * made so far. What is pressed there opens once the board is whole. */
  #soFar(feed: Feed<Board>, soFar: Board | null): TemplateResult {
    const line = html`<p class="dim" data-line="reading">${readingWords(feed.reading!)}</p>`;
    if (soFar === null) return line;
    if (this.#phone) return html`${line}<div class="phone" data-so-far>${this.#now(soFar, { reading: true })}</div>`;
    return html`${line}
      <div data-so-far>
        ${this.#now(soFar, { reading: true })}
        ${this.#unresolved(soFar)}
        ${soFar.rounds.length === 0 ? nothing : this.#board(soFar, { reading: true })}
      </div>`;
  }

  /** The time now and the shared `duration` form, for every length the page shows. */
  #lengths(): Lengths {
    return { now: this.#feed?.now() ?? null, duration };
  }

  #ctx(value: Board): Context {
    return {
      today: value.today, home: value.home, now: this.#feed?.now() ?? null, clock: times, times, duration,
      hasSessions: installed("sessions"),
      kindOf: (round, id) => {
        const found = itemsOf(value).find((one) => one.holder === round && one.id === id);
        return found ? found.kind : null;
      },
    };
  }

  #desk(value: Board): TemplateResult {
    const stale = this.#feed?.failure || this.#feed?.reading ? "stale" : "";
    return html`
      <div class=${stale}>
        ${this.#now(value)}
        ${this.#strip(value)}
        ${this.#unresolved(value)}
        ${this.#trayView(value)}
        ${value.rounds.length + value.unreadable.length === 0 ? this.#empty(value) : this.#board(value)}
      </div>
      ${this.#foot(value)}
      ${this.#address && this.#address.kind !== "round" ? this.#popover(value) : nothing}`;
  }

  /** Right now: the three lists, with what a click on them does. */
  #now(value: Board, { reading = false } = {}): TemplateResult {
    const shown = boardForProject(value, this.#project);
    const workerOf = (one: Doing) => {
      const line = one.stage === null ? null : this.#lineOf(value, one.round, one.stage);
      return line ? lineWorker(line, value.columns) : null;
    };
    const hands: NowHands = {
      lengths: this.#lengths(),
      phone: this.#phone,
      atDesk: AT_DESK,
      reading,
      openCard: this.#anchor.kind === "now" && this.#address ? this.#anchor : null,
      unfolded: this.#nowUnfolded,
      showTurns: this.#showTurns,
      onAsk: (ask, key) => this.#openNow(key, this.#askAddress(ask)),
      onWalk: () => this.#open({ kind: "walk", item: null }),
      onStuck: (one, key) => this.#phone ? this.#toRound(one.round)
        : this.#openNow(key, this.#stuckAddress(one.round, one.stage, shown)),
      onJob: (job, key) => this.#openNow(key, { kind: "wait", holder: job.round, id: job.id }, "job"),
      onRound: (round) => this.#toRound(round),
      onUnfold: (list) => {
        this.#nowUnfolded.add(list);
        this.requestUpdate();
      },
      onTurns: () => {
        this.#showTurns = !this.#showTurns;
        this.requestUpdate();
      },
      sessionOf: (one) => {
        if (!installed("sessions")) return null;
        const worker = workerOf(one);
        const route = sessionRoute(worker);
        return route && worker ? { route, title: sessionWords(worker) } : null;
      },
      onSession: (route) => navigate("sessions", route),
      motionOf: (one) => installed("turns") ? liveMotion(workerOf(one), this.#sessions) : null,
    };
    return nowView(shown, hands);
  }

  /** A build's line on the board, or a design's round line. */
  #lineOf(value: Board, round: string, stage: string | null): Line | null {
    const lines = value.rounds.find((one) => one.name === round)?.lines ?? [];
    return lines.find((line) => (stage === null ? line.kind === "round" : line.stage === stage)) ?? null;
  }

  #askAddress(ask: Ask): Address {
    return ask.kind === "switch" ? { kind: "switch", round: ask.holder, switch: ask.id }
      : { kind: ask.kind, holder: ask.holder, id: ask.id };
  }

  /** A stuck build's record: the step its line is at; a design's, the step its round line
   * is at; the round's card where the board marks no step. */
  #stuckAddress(round: string, stage: string | null, value: Board): Address {
    const line = this.#lineOf(value, round, stage);
    const at = line ? value.columns.findIndex((column, i) => column.part === (stage === null ? "round" : "stage")
                                                           && line.cells[i]?.here) : -1;
    return at === -1 ? { kind: "card", round } : { kind: "step", round, column: value.columns[at].id, stage };
  }

  /** Opens what a card of Right now opens, hung from the card; a second press closes it. */
  #openNow(key: string, address: Address, control: "open" | "job" = "open"): void {
    if (this.#anchor.kind === "now" && this.#anchor.key === key && this.#anchor.control === control
        && this.#address && addressRoute(this.#address) === addressRoute(address)) this.#close();
    else this.#open(address, { anchor: { kind: "now", key, control } });
  }

  /** Opens a round in place and moves focus to its row. A closed round opens its card.
   * A project picker that hides the round is cleared. */
  #toRound(name: string): void {
    const value = this.#feed?.value;
    if (!value) return;
    const round = value.rounds.find((one) => one.name === name);
    if (round) {
      if (this.#project && round.project !== this.#project) this.#project = null;
      this.#openNames.add(name);
      this.#address = { kind: "round", round: name };
      this.#anchor = { kind: "board" };
      this.#record = null;
      this.#roundShown = name;
      this.#revealRound = name;
      this.#moveFocus = true;
      setAddress(MODULE, addressRoute(this.#address));
      this.requestUpdate();
      return;
    }
    if (value.closed.some((one) => one.name === name)) {
      this.#unfolded.add(CLOSED_FOLD);
      this.#open({ kind: "card", round: name });
      return;
    }
    this.#revealRound = name;
    this.#moveFocus = true;
    this.requestUpdate();
  }

  #unresolved(value: Board): TemplateResult | typeof nothing {
    if (value.notices.length === 0) return nothing;
    return html`<section class="noticebox" aria-label="Unresolved queue notices">
      <h2>Unresolved queue notices</h2>
      ${value.notices.map((one) => html`<div class="noticerow" data-notice=${`${one.repo}:${one.line}`}>
        <span class="strong">${one.repo}</span> line ${one.line}: ${one.about ?? "notice"} to
        ${one.to ?? "nobody"} — ${one.delivery}${one.why ? html` <span class="dim">(${one.why})</span>` : nothing}
      </div>`)}</section>`;
  }

  #oneMark(cell: Cell): TemplateResult {
    return html`<moxi-ui-rail size="small"><moxi-ui-mark ${attributes({ state: cell.state, quiet: "",
      label: stateWords(cell) })}></moxi-ui-mark></moxi-ui-rail>`;
  }

  #strip(value: Board): TemplateResult {
    const lengths = this.#lengths();
    const open = this.#anchor.kind === "strip" && this.#address ? this.#anchor.card : null;
    return html`<section class="moxi-section stripsec" aria-labelledby="strip-head">
      <div class="moxi-section-head strip-head"><h2 id="strip-head"><moxi-ui-icon name="time"></moxi-ui-icon>${STRIP_HEAD}</h2>
        <span class="moxi-note">${STRIP_CAPTION}</span></div>
      ${value.recent.length === 0 ? html`<p class="dim">${STRIP_EMPTY}</p>` : html`<div class="strip">
        ${value.recent.map((entry) => {
          const card = stripCard(entry, lengths);
          const key = stripKey(entry);
          const motion = installed("turns") ? recentMotion(entry, this.#sessions) : null;
          const motionPosition = entry.on ? entry.steps.indexOf(entry.on.step) : -1;
          // A landed build's usage words show on hover, and as text in the popover the card opens.
          const landed = landedUsage(value, entry);
          return html`<button type="button" class="card" data-card=${key} aria-expanded=${open === key ? "true" : "false"}
              aria-label=${card.label} title=${landed ? [landed.text, landed.title].filter(Boolean).join(". ") : nothing}
              @click=${() => this.#openStrip(entry)}>
            <span class="top"><span class="slug"><span class="strong">${card.slug}</span>
              <span class="dim">${card.stage}</span></span><span class="dim age">${card.age}</span></span>
            <span class="bottom">${smallRail(entry.cells, card.label, { lengths, motion, position: motionPosition })}<span class="on">${card.on}</span></span>
          </button>`;
        })}</div>`}</section>`;
  }

  #openStrip(entry: Recent): void {
    const step = stripStep(entry);
    if (step === null) return;
    const address: Address = { kind: "step", round: entry.round, column: step, stage: entry.stage };
    const card = stripKey(entry);
    if (this.#anchor.kind === "strip" && this.#anchor.card === card && this.#address) this.#close();
    else this.#open(address, { anchor: { kind: "strip", card } });
  }

  /** No round open: the kit's empty state with the round icon, then the closed rounds. */
  #empty(value: Board): TemplateResult {
    return html`<moxi-ui-empty data-part="empty" icon="round" line=${EMPTY_HEAD} detail=${EMPTY_TEXT}></moxi-ui-empty>
      ${this.#closedFold(value)}`;
  }

  /** Drops a round that has left the board. A project picker does not: the set is by name. */
  #pruneOpen(value: Board): void {
    const names = new Set(value.rounds.map((one) => one.name));
    for (const name of [...this.#openNames]) if (!names.has(name)) this.#openNames.delete(name);
    for (const name of [...this.#eachTimes]) if (!names.has(name)) this.#eachTimes.delete(name);
  }

  /** While a round or a record is open, keep the row order and append a round that arrives. */
  #syncFreeze(rows: readonly { name: string }[]): void {
    const recordOpen = this.#address !== null && this.#address.kind !== "round";
    if (this.#openNames.size > 0 || recordOpen) {
      if (this.#frozen === null) this.#frozen = rows.map((row) => row.name);
      else {
        const seen = new Set(this.#frozen);
        for (const row of rows) if (!seen.has(row.name)) this.#frozen.push(row.name);
      }
    } else this.#frozen = null;
  }

  /** Whether `name` holds the open card, step or item, so closing the row would drop its anchor. */
  #hangsFrom(name: string): boolean {
    const address = this.#address;
    if (!address || address.kind === "round") return false;
    return this.#hungRound(address) === name;
  }

  /** Opens or closes one row. A click writes no address. Closing the row a `round/`
   * address opened clears that address, or the next board would open it again. */
  #toggleRound(name: string): void {
    if (this.#openNames.has(name)) {
      if (this.#hangsFrom(name)) return;
      this.#openNames.delete(name);
      this.#expandWhenRead?.closed.add(name);
      if (this.#address?.kind === "round" && this.#address.round === name) {
        this.#address = null;
        this.#roundShown = null;
        setAddress(MODULE, "");
      }
    } else {
      this.#openNames.add(name);
      this.#expandWhenRead?.closed.delete(name);
    }
    this.requestUpdate();
  }

  /** Closes every row except one whose open card or record needs it. */
  #collapseAll(): void {
    this.#expandWhenRead = null;
    for (const name of [...this.#openNames]) if (!this.#hangsFrom(name)) this.#openNames.delete(name);
    if (this.#address?.kind === "round" && !this.#openNames.has(this.#address.round)) {
      this.#address = null;
      this.#roundShown = null;
      setAddress(MODULE, "");
    }
    this.requestUpdate();
  }

  #board(value: Board, { reading = false } = {}): TemplateResult {
    this.#pruneOpen(value);
    const shown = boardForProject(value, this.#project);
    const view = boxesOf(shown, this.#openNames);
    this.#syncFreeze(view.rows);
    view.rows = keepOrder(view.rows, this.#frozen);
    const hands: BoxHands = {
      open: this.#openNames,
      showDone: this.#showDone,
      project: this.#project,
      projects: [...new Set(value.rounds.map((one) => one.project))].sort(),
      onToggle: (name) => this.#toggleRound(name),
      onExpand: () => {
        if (reading) this.#expandWhenRead = { project: this.#project, closed: new Set() };
        for (const row of view.rows) this.#openNames.add(row.name);
        this.requestUpdate();
      },
      onCollapse: () => this.#collapseAll(),
      onProject: (project) => {
        this.#project = project;
        this.requestUpdate();
      },
      onOpenName: (name) => {
        this.#openNames.add(name);
        this.requestUpdate();
      },
      onShowDone: () => {
        this.#showDone = !this.#showDone;
        this.requestUpdate();
      },
      onCard: (name) => this.#toggle({ kind: "card", round: name }),
      sessionOf: (name) => {
        const round = value.rounds.find((one) => one.name === name);
        return round && installed("sessions") ? roundSession(round, this.#roster) : null;
      },
      onSession: (route) => navigate("sessions", route),
      body: (name) => {
        const round = value.rounds.find((one) => one.name === name);
        if (!round) return nothing;
        return html`${roundPath(round, value, {
          times, lengths: this.#lengths(), hasSessions: installed("sessions"),
          onSession: (route) => navigate("sessions", route),
          onRecord: (column, stage) => this.#toggle({ kind: "step", round: name, column, stage }),
        })}${roundTimes(round, value, {
          lengths: this.#lengths(),
          each: this.#eachTimes.has(name),
          onEach: () => {
            if (!this.#eachTimes.delete(name)) this.#eachTimes.add(name);
            this.requestUpdate();
          },
        })}`;
      },
      closed: this.#closedFold(value),
      usualLink: nothing,
      usualBox: nothing,
    };
    const usual = {
      lengths: this.#lengths(), open: this.#usualOpen, project: this.#project, reading,
      onToggle: () => {
        this.#usualOpen = !this.#usualOpen;
        this.requestUpdate();
      },
    };
    return roundsSection(view, { ...hands, usualLink: usualLink(usual), usualBox: usualSection(value, usual) });
  }

  #flip(key: string): void {
    if (this.#unfolded.has(key)) this.#unfolded.delete(key);
    else this.#unfolded.add(key);
    this.requestUpdate();
  }

  #closedFold(value: Board): TemplateResult | typeof nothing {
    if (value.closed.length === 0) return nothing;
    const open = this.#unfolded.has(CLOSED_FOLD);
    return html`<div class="fold closedfold"><span class="foldin"><button type="button" aria-expanded=${open ? "true" : "false"}
        @click=${() => this.#flip(CLOSED_FOLD)}>${open ? "▾" : "▸"} ${closedFoldText(value.closed)}</button></span></div>
      ${open ? value.closed.map((one) => html`<div class="line closed">
        <span class="name"><button type="button" class="link" data-name=${one.name}
          @click=${() => this.#toggle({ kind: "card", round: one.name })}>${slugOf(one.name)}</button></span>
        <span class="stagecell"></span><moxi-ui-rail data-closed=${one.name}>${value.columns.map((column) => html`<moxi-ui-mark
          ${attributes({ state: "done", settled: "", quiet: "", label: `${column.label}: done` })}></moxi-ui-mark>`)}</moxi-ui-rail>
        <span class="phrase dim">${closedWords(one, times)}</span><span class="age"></span>
      </div>`) : nothing}`;
  }

  #foot(value: Board): TemplateResult {
    const feed = this.#feed!;
    const lines = [...footWords(value, feed.readAt, feed.failure?.why ?? null, value.today, times,
                                feed.behind || feed.reading !== null), ...this.#notes];
    const parked = parkedWords(value);
    // The parked questions' list opens from the foot at the desk only: the phone does not act.
    return html`<div class="foot">${lines.map((one) => (one === parked && !this.#phone
      ? html`<span><button type="button" class="linkish" aria-expanded=${this.#parkedOpen ? "true" : "false"}
          @click=${() => { this.#parkedOpen = !this.#parkedOpen; this.requestUpdate(); }}>${one}</button></span>`
      : html`<span>${one}</span>`))}
      ${this.#parkedOpen && !this.#phone ? this.#parkedList(value) : nothing}</div>`;
  }

  #parkedList(value: Board): TemplateResult {
    return html`<div class="parked" role="list" aria-label=${PARKED_HEAD}>
      ${parkedGroups(value, this.#order(value)).map((group) => html`<div class="ph">${group.holder}</div>
        ${group.rows.map((row) => {
          const key = `${group.holder} ${row.id}`;
          return html`<div role="listitem"><button type="button" class="link parkedrow" data-parked=${key}
              @click=${() => this.#open({ kind: "question", holder: group.holder, id: row.id },
                                        { anchor: { kind: "parked", key } })}>
            <span class="strong">${row.id}</span> ${row.text}</button>
            ${row.until /* noqa: MX7 -- until is a stage */ ? html`<span class="dim">${row.until}</span>` : nothing}</div>`;
        })}`)}</div>`;
  }

  // --- the popover -------------------------------------------------------------------------

  #popover(value: Board): TemplateResult {
    const address = this.#address!;
    const width = popoverWidth(address);
    const close = html`<button type="button" class="x" aria-label="Close" @click=${() => this.#close()}>×</button>`;
    let head: { title: string; sub: string; cell: Cell | null } = { title: "", sub: "", cell: null };
    let body: TemplateResult | typeof nothing = nothing;
    let foot: TemplateResult | typeof nothing = nothing;
    const ctx = this.#ctx(value);
    const read = this.#record?.read ?? null;
    const failed = read?.kind === "failed" ? html`<p class="dim">${read.failure.why}</p>` : nothing;
    const loading = read === null ? html`<p class="dim">${READING}</p>` : nothing;
    if (read?.kind === "record" && address.kind === "step") {
      const cell = this.#cellFor(address, value);
      const top = stepHead(read.record, cell);
      head = { ...top, cell };
      body = html`${this.#tabs(address, value)}${stepSections(read.record, ctx, cell).map((one) => this.#section(one))}
        ${this.#landedSection(address, value)}
        ${this.#drop ? this.#dropConfirm(value) : nothing}`;
      const round = value.rounds.find((one) => one.name === address.round);
      const droppable = round && hasOpenBuild(round, value.columns, address.stage) && this.#drop === null;
      if (this.#anchor.kind === "strip" || droppable) {
        foot = html`${this.#anchor.kind === "strip" ? html`<button type="button" class="walkbtn moxi-button"
            @click=${() => this.#showRound(address)}>${SHOW_LINE}</button>` : nothing}
          ${droppable ? html`<button type="button" class="btn moxi-button" @click=${() => void this.#openDrop(address.round, address.stage!)}>
            Drop this build…</button>` : nothing}`;
      }
    } else if (read?.kind === "record" && (address.kind === "card" || address.kind === "switch")) {
      const card = cardView(read.record, ctx);
      head = { title: card.title, sub: card.sub, cell: null };
      body = html`${card.sections.map((one) => this.#section(one))}
        ${roundLanded(value, address.round).map((one) => this.#section(usageSection(one.stage, one.words)))}
        ${this.#roundRecords(value, address.round)}
        ${this.#switches(value, address.round, address.kind === "switch" ? address.switch : null)}`;
    } else if (read?.kind === "record") {
      const view = itemView(read.record, ctx);
      const item = this.#itemOf(address)!;
      head = { title: view.title, sub: view.sub, cell: { ...DONE, state: "yours", settled: false } };
      body = html`<div class="question">${view.text}</div>
        ${view.lines.map((one) => html`<div class="dim keeps">${one}</div>`)}
        ${this.#itemBody(item, read.record, view, value)}
        ${view.passage ? this.#passage(view.passage) : nothing}
        ${view.see ? html`<div class="dim keeps">${view.see}</div>` : nothing}`;
      foot = this.#itemFoot(item, read.record, view, value);
    } else if (address.kind === "step") {
      head = { title: stepName(address.column, address.stage), sub: address.round, cell: this.#cellFor(address, value) };
      body = html`${this.#tabs(address, value)}`;
    }
    const at = this.#sequenceAt();
    const walk = at !== -1 && this.#sequence.length > 1 ? html`<span class="grow"></span>
      <button type="button" class="walkbtn moxi-button" aria-label="Previous" ?disabled=${at === 0} @click=${() => this.#walk(-1)}>‹</button>
      <span>${walkFoot(at, this.#sequence.length)}</span>
      <button type="button" class="walkbtn moxi-button" aria-label="Next" ?disabled=${at === this.#sequence.length - 1}
        @click=${() => this.#walk(1)}>›</button>` : nothing;
    return html`<moxi-ui-popover class="pop ${width > POP_WIDTH ? "wide" : ""}" label=${head.title}
        @moxi-popover-close=${(event: CustomEvent<PopoverClose>) => this.#onPopClose(event)}>
      <div class="phead">${head.cell ? this.#oneMark(head.cell) : nothing}<div class="titles">
        <div class="title">${head.title}</div><div class="dim">${head.sub}</div></div>${close}</div>
      <div class="body">${loading}${failed}${body}</div>
      ${foot !== nothing || walk !== nothing ? html`<div class="pfoot">${foot}${walk}</div>` : nothing}
    </moxi-ui-popover>`;
  }

  /** A landed build's usage in the popover or sheet of one of its steps: the strip card's
   * own build where the step was opened from it, else its stage's newest landed one. */
  #landedSection(address: Extract<Address, { kind: "step" }>, value: Board): TemplateResult | typeof nothing {
    const anchor = this.#anchor;
    const entry = anchor.kind === "strip" ? value.recent.find((one) => stripKey(one) === anchor.card) ?? null : null;
    const words = entry ? landedUsage(value, entry) : stageLanded(value, address.round, address.stage);
    return words ? this.#section(usageSection(address.stage, words)) : nothing;
  }

  #cellFor(address: Extract<Address, { kind: "step" }>, value: Board): Cell | null {
    return stepCell(value, address);
  }

  /** A stage step's tabs: its stage's steps as a rail, the open one marked. */
  #tabs(address: Extract<Address, { kind: "step" }>, value: Board): TemplateResult | typeof nothing {
    if (!address.stage) return nothing;
    const round = value.rounds.find((one) => one.name === address.round);
    const line = round?.lines.find((one) => one.stage === address.stage);
    const entry = value.recent.find((one) => one.round === address.round && one.stage === address.stage);
    const tabs = line ? value.columns.map((column, i) => ({ column, cell: line.cells[i] ?? null }))
                          .filter((one) => one.column.part === "stage" && one.cell !== null)
                      : entry ? stripTabs(entry, value.columns) : [];
    if (tabs.length === 0) return nothing;
    const slug = slugOf(address.round);
    return html`<moxi-ui-rail class="tabs" @moxi-rail-mark=${(event: Event) => {
        const key = (event as CustomEvent<{ key: string | null }>).detail?.key;
        if (key) this.#open({ ...address, column: parseMarkKey(key).column }, { anchor: this.#anchor });
      }}>${tabs.map(({ column, cell }) => html`<moxi-ui-mark ${attributes(cell === null ? { state: null } : {
        ...markAttributes(column, address.stage, slug, cell, { open: column.id === address.column, lengths: this.#lengths() }),
        word: column.label, count: null, here: null })}></moxi-ui-mark>`)}</moxi-ui-rail>`;
  }

  /** `Show its round`: opens that round in place. A closed round unfolds its name. */
  #showRound(address: Extract<Address, { kind: "step" }>): void {
    const value = this.#feed?.value;
    if (!value) return;
    const round = value.rounds.find((one) => one.name === address.round);
    if (round) {
      if (this.#project && round.project !== this.#project) this.#project = null;
      this.#openNames.add(round.name);
      this.#address = { kind: "round", round: round.name };
      this.#anchor = { kind: "board" };
      this.#record = null;
      this.#sequence = [];
      this.#roundShown = round.name;
      this.#revealRound = round.name;
      this.#moveFocus = true;
      setAddress(MODULE, addressRoute(this.#address));
      this.requestUpdate();
      return;
    }
    this.#unfolded.add(CLOSED_FOLD);
    this.#close({ focus: false });
    void this.updateComplete.then(() => {
      const root = this.renderRoot as ShadowRoot;
      root.querySelector(`[data-name="${CSS.escape(address.round)}"]`)?.scrollIntoView({ block: "center" });
    });
  }

  #passage(passage: { from: string; text: string }): TemplateResult {
    const whole = this.#shown.has("passage");
    return html`<div><div class="strong">${passage.from}</div>
      <div class="passage ${whole ? "" : "cut"}">${passage.text}</div>
      ${whole ? nothing : html`<button type="button" class="linkish" @click=${() => {
        this.#shown.add("passage");
        this.requestUpdate();
      }}>${READ_PASSAGE}</button>`}</div>`;
  }

  #roundRecords(value: Board, name: string): TemplateResult | typeof nothing {
    const round = value.rounds.find((one) => one.name === name);
    const steps = round ? roundSteps(round, value.columns) : [];
    if (!steps.length) return nothing;
    return html`<div class="sec"><h3>Round records</h3><ul class="roundrecords">
      ${steps.map((column) => html`<li><button type="button" class="linkish"
        @click=${() => this.#open({ kind: "step", round: name, column: column.id, stage: null })}>
        ${column.label}</button></li>`)}</ul></div>`;
  }

  /** The round's switches that wait on the operator, in its card; the one a `switch/`
   * address names is marked. */
  #switches(value: Board, round: string, marked: string | null): TemplateResult | typeof nothing {
    const mine = switchesOf(value, round);
    if (mine.length === 0) return nothing;
    return html`<div class="sec switches"><h3>Switches</h3>${mine.map((one) => html`<div class="switchrow"
        data-switch=${one.id} ?data-switch-marked=${one.id === marked}>
      <div class="row"><span class="t-dim">${one.id}</span> <span class=${one.id === marked ? "t-strong" : ""}>${one.what}</span></div>
      ${one.how ? html`<div class="row t-dim">${one.how}</div>` : nothing}
      ${one.command ? html`<div class="well">${one.command}</div>` : nothing}</div>`)}</div>`;
  }

  #section(one: Section): TemplateResult {
    return html`<div class="sec">${one.head ? html`<h3>${one.head}</h3>` : nothing}
      ${one.rows.map((row) => html`<div class="row">${row.map((piece) => this.#piece(piece))}</div>`)}
      ${one.folds.map((fold) => this.#shown.has(`${one.head}|${fold.label}`)
        ? fold.rows.map((row) => html`<div class="row">${row.map((piece) => this.#piece(piece))}</div>`)
        : html`<button type="button" class="foldbtn" @click=${() => {
            this.#shown.add(`${one.head}|${fold.label}`);
            this.requestUpdate();
          }}>${fold.label}</button> `)}
      ${one.wells.map((command) => html`<div class="well">${command}</div>`)}</div>`;
  }

  #piece(piece: Piece): TemplateResult {
    const classes = `${piece.mono ? "mono" : ""} ${piece.tone ? `t-${piece.tone}` : ""} ${piece.keepsBreaks ? "keeps" : ""}`;
    if (piece.open && piece.open.kind !== "key") {
      const to = piece.open;
      // A ruling opened from a card hangs where the card did.
      const anchor = to.kind === "ruling" ? this.#anchor : undefined;
      return html`<button type="button" class="linkish ${classes}" @click=${() => this.#open(to, { anchor })}>${piece.text}</button> `;
    }
    if (piece.session) {
      const route = piece.session;
      return html`<a class=${classes} href=${`/m/sessions/${route}`} @click=${(event: Event) => {
        event.preventDefault();
        navigate("sessions", route);
      }}>${piece.text}</a>`;
    }
    return html`<span class=${classes}>${piece.text}</span>`;
  }

  // --- acting ------------------------------------------------------------------------------

  #reach(value: Board): Reach {
    return { comms: this.#hasComms(), to: this.#to, leadOf: leadsKnown(leadOf(value), this.#tray.drafts),
             fromProject: leadFromProject(value) };
  }

  /** Whether the page server sends through comms: what `/api/agents` said, else whether
   * the shell lists comms. */
  #hasComms(): boolean {
    return this.#comms ?? installed("comms");
  }

  /** Whether the open popover is an item's with a form to answer it; none at phone width. */
  #answering(): boolean {
    const item = this.#itemOf(this.#address);
    const read = this.#record?.read;
    return !this.#phone && item !== null && read?.kind === "record" && this.#answerable(item, read.record);
  }

  /** Whether the item's popover offers its form now (`isAnswerable`). */
  #answerable(item: ItemRef, record: RecordValue): boolean {
    return isAnswerable(item.kind, record.item?.state ?? "open", this.#tray.of(item.holder, item.id),
                        { fresh: this.#record?.seen === this.#acts });
  }

  /** Enter adds the answer to the tray; an option's key, or 1 to 4, picks it. */
  #onAnswerKey(event: KeyboardEvent, target: HTMLElement | undefined): boolean {
    if (target?.tagName === "BUTTON") return false;
    const read = this.#record?.read;
    const item = this.#itemOf(this.#address);
    if (!item || read?.kind !== "record") return false;
    if (event.key === "Enter") {
      event.preventDefault();
      this.#add(item, read.record);
      return true;
    }
    const options = item.kind === "question" && read.record.item?.state !== "parked" ? read.record.item?.options ?? [] : [];
    const at = /^[1-4]$/.test(event.key) ? Number(event.key) - 1 : -1;
    const option = options.find((one) => one.key === event.key) ?? options[at];
    if (!option) return false;
    event.preventDefault();
    this.#form = { ...this.#form, choice: { kind: "pick", chose: option.key }, ruling: "" };
    this.requestUpdate();
    return true;
  }

  /** The draft the open form makes; null when it holds no answer. */
  #formDraft(item: ItemRef, record: RecordValue): Draft | null {
    const form = this.#form;
    const about = record.item?.text ?? record.ruling?.text ?? "";
    const text = form.text.trim();
    if (form.correcting) return text ? draftOf(item.holder, form.correcting, "correct", { text, about }) : null;
    if (item.kind === "question" && record.item?.state === "parked") return draftOf(item.holder, item.id, "unpark", { about });
    const ruling = form.ruling.trim();
    if (item.kind === "question" && ruling) return draftOf(item.holder, item.id, "answered-by", { ruling, about });
    if (form.choice) {
      return draftOf(item.holder, item.id, form.choice.kind, {
        chose: form.choice.chose, about, text: form.choice.kind === "done" && this.#hasComms() ? text : null });
    }
    if (item.kind === "question" && text) return draftOf(item.holder, item.id, "words", { text, about });
    return null;
  }

  /** Adds the form's answer to the tray; in the walk, moves on to the next item. */
  #add(item: ItemRef, record: RecordValue, draft: Draft | null = this.#formDraft(item, record)): Draft | null {
    if (draft === null) return null;
    this.#tray.add(draft);
    this.#form = { ...EMPTY_FORM };
    if (this.#address?.kind === "walk" && this.#sequenceAt() < this.#sequence.length - 1) this.#walk(1);
    this.requestUpdate();
    return draft;
  }

  async #sendNow(item: ItemRef, record: RecordValue, draft: Draft | null = this.#formDraft(item, record)): Promise<void> {
    if (draft === null) return;
    this.#tray.add(draft);
    this.#form = { ...EMPTY_FORM };
    await this.#send([draft]);
  }

  /** Posts drafts to the answers route with the To choice, in as many posts as its caps
   * need, and takes the receipts. A draft over a cap of its own stays in the tray with
   * its row saying why. A post that gets no answer leaves its drafts and the ones after
   * it as they were: their act ids make a second try safe. */
  async #send(drafts: readonly Draft[]): Promise<void> {
    if (this.#sending || drafts.length === 0) return;
    this.#sending = true;
    this.#sendNote = null;
    this.requestUpdate();
    try {
      this.#sendNote = await sendDrafts(this.#tray, drafts, this.#to, (body) => api(MODULE, "api/answers", body),
                                        (post) => this.#readAnswered(post));
    } finally {
      this.#sending = false;
      this.requestUpdate();
    }
  }

  /** When a send answered the open item, reads its record again, and offers its form
   * only from that read on. */
  #readAnswered(sent: readonly Draft[]): void {
    const item = this.#itemOf(this.#address);
    if (item === null || !sent.some((one) => one.holder === item.holder && one.item === item.id)) return;
    this.#acts += 1;
    void this.#readRecord(this.#address!);
  }

  async #readAgents(): Promise<void> {
    const answer = await api(MODULE, "api/agents");
    const names = answer.data?.agents;
    this.#agents = answer.status === 200 && Array.isArray(names) ? names.filter((one) => typeof one === "string") : [];
    this.#agentsWhy = answer.status === 200 ? answer.data?.reason ?? null : failureWhy(answer.status);
    if (answer.status === 200 && typeof answer.data?.comms === "boolean") this.#comms = answer.data.comms;
    this.requestUpdate();
  }

  /** The To picker: each round's lead, or one agent comms knows. */
  #picker(value: Board): TemplateResult | typeof nothing {
    if (!this.#hasComms()) return nothing;
    const names = [...new Set([...(this.#agents ?? []), ...(this.#to === EACH ? [] : [this.#to])])];
    const notLed = this.#to === EACH ? [] : [...new Set(this.#tray.drafts.map((one) => one.holder))]
      .filter((holder) => this.#reach(value).leadOf(holder) !== this.#to);
    return html`<label>To <select aria-label="Send to" @focus=${() => void this.#readAgents()} @change=${(event: Event) => {
        this.#to = (event.target as HTMLSelectElement).value;
        this.requestUpdate();
      }}><option value=${EACH} ?selected=${this.#to === EACH}>${eachLeadWords(this.#tray.drafts, this.#reach(value))}</option>
      ${names.map((name) => html`<option value=${name} ?selected=${this.#to === name}>${name}</option>`)}</select></label>
      ${this.#agentsWhy ? html`<span class="dim">${this.#agentsWhy}</span>` : nothing}
      ${notLed.length ? html`<span class="dim">${this.#to} does not lead ${notLed.join(", ")}</span>` : nothing}`;
  }

  #trayView(value: Board): TemplateResult | typeof nothing {
    const tray = this.#tray;
    if (tray.drafts.length + tray.sent.length === 0 && this.#sendNote === null) return nothing;
    const host = this.#trayHost(value);
    const going = sendable(tray.drafts, host.reach);
    return html`<section class="tray" aria-label="Your answers">
      <div><h2>Your answers</h2> <span class="dim">${tray.drafts.length}</span></div>
      <div class="rule">${host.reach.comms ? RULE_LINE : RULE_LINE_ALONE}</div>
      ${tray.drafts.map((draft) => trayRow(draft, host))}
      <div class="sendrow">${this.#picker(value)}<span class="grow"></span>
        <button type="button" class="btn accent moxi-button moxi-primary" ?disabled=${this.#sending || going.length === 0}
          @click=${() => void this.#send(going)}>${sendWords(tray.drafts, host.reach)}</button></div>
      ${this.#sendNote ? html`<div class="t-failed">${this.#sendNote}</div>` : nothing}
      ${tray.sent.length + tray.value.messages.length ? html`<div><span class="strong">Sent</span>
        <button type="button" class="linkish" @click=${() => { tray.clearSent(); this.requestUpdate(); }}>Clear</button></div>
        ${tray.sent.map((draft) => sentRow(draft, host))}
        ${tray.value.messages.length ? html`<div class="messages" aria-label="Messages sent">${tray.value.messages.map(
          (one) => html`<div class=${one.refused ? "t-failed" : "dim"}>${messageWords(one, { today: value.today, clock: times })}</div>`)}
        </div>` : nothing}` : nothing}
    </section>`;
  }

  /** The tray's rows' host: this page's tray, To choice, sending and correction. */
  #trayHost(value: Board): TrayHost {
    return {
      tray: this.#tray, reach: this.#reach(value), today: value.today, times, sending: this.#sending, editing: this.#editing,
      edit: (act) => { this.#editing = act; this.requestUpdate(); },
      send: (drafts) => void this.#send(drafts),
      correction: (draft) => this.#correction(draft),
      redraw: () => this.requestUpdate(),
    };
  }

  /** `Not what I said…` on a line of a receipt that names a recorded ruling. */
  #correction(draft: Draft): TemplateResult | typeof nothing {
    const ruling = correctableRuling(draft);
    if (ruling === null) return nothing;
    const correcting = this.#form.correcting === ruling;
    return html`<div class="acts">
      <button type="button" class="btn moxi-button" aria-expanded=${correcting ? "true" : "false"} @click=${() => {
          this.#form = { ...EMPTY_FORM, correcting: correcting ? null : ruling };
          this.requestUpdate();
        }}>Not what I said…</button></div>
      ${correcting ? html`<textarea aria-label="What you said" .value=${this.#form.text} @input=${(event: Event) => {
          this.#form = { ...this.#form, text: (event.target as HTMLTextAreaElement).value };
        }}></textarea><div class="acts"><button type="button" class="btn accent moxi-button moxi-primary" @click=${() => {
          const text = this.#form.text.trim();
          if (!text) return;
          this.#addDraft(draftOf(draft.holder, ruling, "correct", { text, about: draft.about }));
          this.#form = { ...EMPTY_FORM };
        }}>Add to answers</button></div>` : nothing}`;
  }

  #addDraft(draft: Draft): Draft {
    this.#tray.add(draft);
    this.requestUpdate();
    return draft;
  }

  /** An item's popover body: a question's prepared answer and its options to pick, or a
   * parked question's parking. */
  #itemBody(item: ItemRef, record: RecordValue, view: ItemView, value: Board): TemplateResult {
    const parked = item.kind === "question" ? parkingWords(record, value.today, times) : "";
    const lead = leadOf(value)(item.holder);
    const prepared = item.kind === "question" ? preparedView(record.item?.prepared, lead) : null;
    const open = item.kind === "question" && record.item?.state !== "parked"
      && (record.item?.state ?? "open") === "open";
    const chosen = this.#form.choice?.kind === "pick" ? this.#form.choice.chose : null;
    return html`${parked ? html`<div>${parked}</div>${record.ruling?.record ? html`<div class="mono dim">
        ${record.ruling.record}</div>` : nothing}` : nothing}
      ${prepared ? html`<div class="dim">${prepared.line}</div>` : nothing}
      ${view.options.map((one) => open && item.kind === "question"
        ? html`<button type="button" class="option pick" aria-pressed=${chosen === one.key ? "true" : "false"}
            @click=${() => { this.#form = { ...this.#form, choice: { kind: "pick", chose: one.key }, ruling: "" };
                             this.requestUpdate(); }}>
            <span class="k">${one.key}</span><span>${one.text}</span>
            ${prepared?.recommend === one.key ? html`<span class="rec">${RECOMMENDED}</span>` : nothing}</button>`
        : html`<div class="option"><span class="k">${one.key}</span><span>${one.text}</span>
            ${prepared?.recommend === one.key ? html`<span class="rec">${RECOMMENDED}</span>` : nothing}</div>`)}`;
  }

  /** An item's popover foot: the tray's row or receipt for it, then the form that answers
   * it, by kind. */
  #itemFoot(item: ItemRef, record: RecordValue, view: ItemView, value: Board): TemplateResult {
    const reach = this.#reach(value);
    const comms = reach.comms;
    const row = this.#tray.of(item.holder, item.id);
    const state = record.item?.state ?? "open";
    const answerable = this.#answerable(item, record);
    const choose = (kind: Kind, label: string) => html`<button type="button" class="btn moxi-button"
        aria-pressed=${this.#form.choice?.kind === kind ? "true" : "false"}
        @click=${() => { this.#form = { ...this.#form, choice: { kind, chose: null } }; this.requestUpdate(); }}>${label}</button>`;
    const box = (label: string) => html`<textarea aria-label=${label} placeholder=${label} .value=${this.#form.text}
        @input=${(event: Event) => { this.#form = { ...this.#form, text: (event.target as HTMLTextAreaElement).value };
                                     this.requestUpdate(); }}></textarea>`;
    let form: TemplateResult | typeof nothing = nothing;
    if (answerable && item.kind === "question" && state === "parked") {
      form = html`<div class="acts"><span>Unpark takes the parking back: the question is open again.</span></div>`;
    } else if (answerable && item.kind === "question") {
      form = html`${box("Or answer in your own words")}<label class="ruling"><span>Or answered by an earlier ruling</span>
        <input type="text" aria-label="Answered by an earlier ruling" placeholder="C3, S2 or project/round:C4"
          .value=${this.#form.ruling} @input=${(event: Event) => {
            this.#form = { ...this.#form, ruling: (event.target as HTMLInputElement).value, choice: null };
            this.requestUpdate(); }}></label>`;
    } else if (answerable && item.kind === "decision") {
      form = html`<div class="acts">${choose("accept", "Accept")}${choose("reject", "Reject")}</div>`;
    } else if (answerable && item.kind === "ruling") {
      form = html`<div class="acts"><button type="button" class="btn moxi-button"
          aria-expanded=${this.#form.correcting ? "true" : "false"} @click=${() => {
            this.#form = { ...EMPTY_FORM, correcting: this.#form.correcting ? null : item.id };
            this.requestUpdate();
          }}>Not what I said…</button></div>${this.#form.correcting ? box("What you said") : nothing}`;
    } else if (answerable && item.kind === "wait") {
      form = html`<div class="acts">${choose("done", "I've done it")}</div>${comms && this.#form.choice?.kind === "done"
        ? box("A note for the lead (optional)") : nothing}`;
    }
    const draft = answerable ? this.#formDraft(item, record) : null;
    const parkedNow = item.kind === "question" && state === "parked";
    const acts = answerable ? html`<div class="acts">
        <button type="button" class="btn accent moxi-button moxi-primary" ?disabled=${draft === null} @click=${() => this.#add(item, record)}>
          ${parkedNow ? "Unpark" : "Add to answers"}</button>
        ${draft !== null && goesOnSend(draft, reach) ? html`<button type="button" class="btn moxi-button" ?disabled=${this.#sending}
          @click=${() => void this.#sendNow(item, record)}>${sendNowWords(draft, reach)}</button>`
          : nothing}
        ${item.kind === "question" && state === "open" ? html`${comms ? html`<button type="button" class="btn moxi-button"
            @click=${() => this.#add(item, record, draftOf(item.holder, item.id, "explain",
                                                            { text: this.#form.text, about: view.text }))}>
            Ask the lead to explain</button>` : nothing}
          <button type="button" class="btn moxi-button" @click=${() => this.#add(item, record, draftOf(item.holder, item.id, "park",
                                                                                          { about: view.text }))}>
            Park</button>` : nothing}
      </div>` : nothing;
    const inTray = row && !row.receipt ? html`<div class="receipt"><span>In your answers: ${kindWords(row)}${row.text
        ? ` "${row.text}"` : ""}</span><span class="dim">${chipOf(row, reach)}</span></div>` : nothing;
    return html`${inTray}${row?.receipt ? receiptView(row, this.#trayHost(value)) : nothing}
      ${row?.receipt?.state === "kept" ? this.#keptActs(row, value, reach) : nothing}
      ${answerable ? html`<div class="answer">${form}</div>${acts}` : nothing}`;
  }

  /** A kept draft's To picker in its popover, and `Send now` once it has a recipient. */
  #keptActs(row: Draft, value: Board, reach: Reach): TemplateResult {
    const to = recipientWords(row, reach);
    return html`<div class="sendrow">${this.#picker(value)}${to !== null && overCap(row) === null
      ? html`<button type="button" class="btn moxi-button" ?disabled=${this.#sending} @click=${() => void this.#send([row])}>
          Send now to ${to}</button>` : nothing}</div>`;
  }

  async #openDrop(round: string, stage: string): Promise<void> {
    const act = mintId();
    this.#drop = { round, stage, act, facts: null, why: null, receipt: null, busy: false, lost: null };
    this.requestUpdate();
    const enc = encodeURIComponent;
    const answer = await api(MODULE, `api/drop?round=${enc(round)}&stage=${enc(stage)}`);
    if (this.#drop?.act !== act) return;
    if (answer.status === 200 && answer.data) this.#drop = { ...this.#drop, facts: answer.data as DropFacts };
    else this.#drop = { ...this.#drop, why: failureWhy(answer.status) };
    this.requestUpdate();
  }

  async #dropNow(): Promise<void> {
    const drop = this.#drop;
    if (drop === null || drop.busy) return;
    this.#drop = { ...drop, busy: true };
    this.requestUpdate();
    const answer = await api(MODULE, "api/drop/build", { round: drop.round, stage: drop.stage, act: drop.act });
    if (this.#drop?.act !== drop.act) return;
    if (answer.status !== 200 || !answer.data) {
      // The drop may have run: Drop again posts the same act id, which runs it at most once.
      this.#drop = { ...this.#drop, busy: false, lost: failureWhy(answer.status) };
      this.requestUpdate();
      return;
    }
    const receipt = answer.data as Receipt;
    this.#drop = { ...this.#drop, busy: false, lost: null, receipt };
    if (receipt.state === "refused") void this.#feed?.refresh();
    this.requestUpdate();
  }

  #dropConfirm(value: Board): TemplateResult {
    const drop = this.#drop!;
    const keep = html`<button type="button" class="btn moxi-button" @click=${() => { this.#drop = null; this.requestUpdate(); }}>
      ${drop.receipt ? "Close" : "Keep it"}</button>`;
    if (drop.receipt) {
      return html`<div class="confirm" role="status">${dropReceipt(drop.receipt, value.today, value.home, times)
        .map((one) => html`<div>${one}</div>`)}<div class="acts">${keep}</div></div>`;
    }
    if (drop.why) return html`<div class="confirm"><div class="t-failed">${drop.why}</div><div class="acts">${keep}</div></div>`;
    if (drop.facts === null) return html`<div class="confirm dim">${READING}</div>`;
    if (!drop.facts.open) {
      return html`<div class="confirm"><div>${drop.facts.reason ?? "No open build to drop."}</div>
        <div class="acts">${keep}</div></div>`;
    }
    return html`<div class="confirm" role="group" aria-label="Drop ${drop.stage}'s build">
      ${dropLines(drop.facts, value.today, value.home, times).map((one) => html`<div class="sec"><h3>${one.head}</h3>
        ${one.rows.map((row) => html`<div class="row">${row}</div>`)}</div>`)}
      ${drop.lost ? html`<div class="t-failed">The drop got no answer (${drop.lost}), so it may or may not have run.
        Drop again sends the same drop once more, and it runs at most once.</div>` : nothing}
      <div class="acts"><button type="button" class="btn moxi-button" ?disabled=${drop.busy}
        @click=${() => void this.#dropNow()}>${drop.lost ? "Drop again" : `Drop ${drop.stage}'s build`}</button>${keep}</div></div>`;
  }

  // --- the phone ---------------------------------------------------------------------------

  #phoneView(value: Board): TemplateResult {
    const lengths = this.#lengths();
    const recent = html`<div class="moxi-section-head phonehead"><h2><moxi-ui-icon name="time"></moxi-ui-icon>${STRIP_HEAD}</h2></div>${value.recent.slice(0, 5).map((entry) => {
      const card = stripCard(entry, lengths);
      const motion = installed("turns") ? recentMotion(entry, this.#sessions) : null;
      const motionPosition = entry.on ? entry.steps.indexOf(entry.on.step) : -1;
      const landed = landedUsage(value, entry);
      return html`<div class="recent"><span class="strong">${card.slug}</span><span class="dim">${card.stage}</span>
        ${smallRail(entry.cells, card.label, { lengths, motion, position: motionPosition })}<span class="on">${card.on}</span>
        <span class="dim">${card.age}</span>
        ${landed ? html`<span class="usage" data-usage=${stripKey(entry)}>${landedWords(entry.stage, landed).text}</span>` : nothing}</div>`;
    })}`;
    return html`<div class="phone ${this.#feed?.failure || this.#feed?.reading ? "stale" : ""}">
      ${this.#now(value)}
      ${recent}
      ${this.#unresolved(value)}
      ${value.rounds.length + value.unreadable.length === 0 ? this.#empty(value) : this.#board(value)}
      ${this.#foot(value)}
    </div>
    ${this.#phoneSheet(value)}`;
  }

  #phoneSheet(value: Board): TemplateResult | typeof nothing {
    const address = this.#address;
    if (address?.kind === "step") {
      const cell = this.#cellFor(address, value);
      const read = this.#record?.read;
      const tabs = this.#tabs(address, value);
      if (read?.kind === "record") {
        const head = stepHead(read.record, cell);
        return this.#sheet(head.title, html`<p class="dim">${head.sub}</p>${tabs}
          ${stepSections(read.record, this.#ctx(value), cell).map((one) => this.#section(one))}
          ${this.#landedSection(address, value)}`);
      }
      return this.#sheet(stepName(address.column, address.stage), html`${tabs}
        <p class="dim">${read?.kind === "failed" ? read.failure.why : READING}</p>`);
    }
    if (address?.kind === "wait") {
      const read = this.#record?.read;
      if (read?.kind !== "record") {
        const message = read?.kind === "failed" ? read.failure.why : READING;
        return this.#sheet(`Job ${address.id}`, html`<p class="dim">${message}</p>`);
      }
      const view = itemView(read.record, this.#ctx(value));
      return this.#sheet(view.title, html`<div class="dim">${view.sub}</div><p>${view.text}</p>
        ${view.lines.map((line) => html`<div class="dim keeps">${line}</div>`)}`);
    }
    if (address?.kind !== "card" && address?.kind !== "switch") return nothing;
    const round = this.#roundOf(address, value);
    if (!round) return nothing;
    const marked = address.kind === "switch" ? address.switch : null;
    return this.#roundSheet(round, value, marked);
  }

  #sheet(title: string, body: TemplateResult): TemplateResult {
    return html`<div class="sheet" role="dialog" aria-label=${title}>
      <button type="button" class="x" aria-label="Close"
        @click=${() => this.#close()}>×</button>
      <div class="strong sheetslug">${title}</div>
      ${body}
    </div>`;
  }

  #roundSheet(round: Round, value: Board, marked: string | null): TemplateResult {
    const questions = sheetQuestions(value, round.name);
    return this.#sheet(round.slug, html`<div class="dim">${round.project}</div>
      ${round.description ? html`<p>${round.description}</p>` : nothing}
      ${roundLanded(value, round.name).map((one) => this.#section(usageSection(one.stage, one.words)))}
      ${this.#roundRecords(value, round.name)}
      ${questions.length ? html`${questions.map((one) => html`<p>${one}</p>`)}<p class="dim">${AT_DESK}</p>` : nothing}
      ${holdLines(round.on_hold).map((line) => html`<p class="onhold" data-on-hold=${round.name}>${line}</p>`)}
      ${(round.stalls ?? []).map((stall) => html`<p class="stall" data-stall=${`${stall.scope}:${stall.step}`}>
        Stalled at ${stall.scope} ${stall.step}</p>`)}
      ${this.#switches(value, round.name, marked)}`);
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, RoundsPage);

declare global {
  interface HTMLElementTagNameMap {
    [TAG]: RoundsPage;
  }
}
