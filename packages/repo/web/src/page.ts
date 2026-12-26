// <moxi-repo-page route="...">: repo's Git hooks page, drawn with the kit's `kitStyles` in
// the page's column (`.moxi-page`). Under the shell's top line, from top to bottom:
//
// - The header: `Git hooks`; under it one summary line, the verdict's words when there is
//   nothing to say (by the done mark when every repo runs its hooks), else how many repos
//   and pieces, each number in the text's colour, and `read <time>` at its end; `Add a
//   repo` at the right while acts are offered.
// - What needs you (`Hooks`), one box only while something needs the user or warns: its
//   first line the verdict, by the `yours` mark and at weight 600 while something needs the
//   user; then each item split by hairlines, in three lines (what, where, the fix with
//   `Copy` or one sentence), past five items the warnings folded to one line with `Show`.
//   An item made from a record has `Show` for the record's whole text. Nothing else is
//   folded behind a button.
// - `Repos`: `Add a repo` opened at its top; one box with one table (`role="table"`), its
//   column labels, then one `<moxi-ui-row layout="table">` per repo: its name, its pieces
//   in run order, its state as a plain mark and words, its latest news, and its one act
//   while closed (Refresh or Add). The news of a need is the row's problem line. The
//   row's chevron, or a click on its line, opens it in place. With projects, the `No
//   hooks` group's heading row and a row per project with its Add, five shown and the rest
//   behind `Show`. With no repo and no project, `<moxi-ui-empty>` in the table's place.
// - `Pieces`: a box with how many pieces installed modules offer, folded to one line with
//   `Show`, and each declaration that can't be offered.
//
// Under 960 px of box the Latest column goes, then Pieces; the opened row says both. At
// 720 px and under each row is a stacked card, a cell a line with its label.
//
// The models (`items-model.ts`, `rows-model.ts`, `pieces-model.ts`, `frame-model.ts`)
// give every word; this file places them. No accent: bad news rises by its order and
// weight 600, and only the failed mark takes the failed colour.
//
// The address: the route opens the page (`""`), a repo (`repo/<name>`), its `Add a piece`
// list (`repo/<name>/add`), a project's first repo (`project/<key>`), `Add a repo` (`add`)
// or `Pieces` shown (`pieces`). A route is opened once the repos are read; a name that is
// no repo opens the page with one dim line at its foot. One thing is open at a time, and
// the page rewrites the browser's address with `history.replaceState` whenever what is
// open changes.
//
// The states: nothing for 400 ms, then `Reading…`; a read that fails, one failure notice
// with its first line and the last value under it, dim with no acts; the listing's error,
// one failure notice with its detail; a 404, nothing drawn.
//
// It reads `/api/repos` when it opens, when its tab is shown again, every 60 seconds while
// shown, and when an act answers, before it draws the answer.
//
// With services installed, an auto-commit whose module names the timer that runs it links
// to that timer's row on the Services page; without it, no link is drawn.

import { css, html, LitElement, noChange, nothing } from "lit";
import type { TemplateResult } from "lit";
import { Directive, directive, PartType } from "lit/directive.js";
import type { ElementPart, PartInfo } from "lit/directive.js";
import { repeat } from "lit/directives/repeat.js";
import { api, installed, kitStyles, navigate, readLater, times, WaitClock } from "/m/ui/client.js";

import {
  actRequest, addRows, answerView, confirmView, folderLine, planFailWords, planPath, refreshCommand, rowAddTitle, transportView,
  sentPieces,
} from "./acts-model.ts";
import type { Act, AnswerView, ConfirmView } from "./acts-model.ts";
import { Feed, parseAnswer, parseHistory, parsePlanned } from "./feed.ts";
import type { Command, Plan, RecordRow, Repos } from "./feed.ts";
import {
  NOTHING_OPEN, noSuchRepo, pageState, parseRoute, pathToWrite, READING, READING_AFTER_MS, REFRESH_MS, rowAddress,
  rowNamed, SERVER_ERROR,
} from "./frame-model.ts";
import type { Address } from "./frame-model.ts";
import { fullWords, historyLine, OLDER } from "./history-model.ts";
import type { EarlierHistory, HistoryLine } from "./history-model.ts";
import { foldedLine, itemsOf, timeWords, verdict } from "./items-model.ts";
import type { Item, Verdict } from "./items-model.ts";
import { openedView, turnOffView } from "./opened-model.ts";
import type { AutoView, EventView, OpenedView, PieceLine, RulesView, TodayLine } from "./opened-model.ts";
import { piecesView } from "./pieces-model.ts";
import type { PiecesView } from "./pieces-model.ts";
import { COLUMNS, headerOf, noHooksShown, reposView, shownNames } from "./rows-model.ts";
import type { NoHooks, ReposView, RowView } from "./rows-model.ts";
import { offeredOrder } from "./pieces-model.ts";
import { homeForm } from "./words.ts";

const TAG = "moxi-repo-page";

/** The words the page draws itself. */
const TITLE = "Git hooks";
const HOOKS = "Hooks";
const REPOS = "Repos";
const PIECES = "Pieces";
const CLOSE = "Close";
/** The chevron column's label and the act column's, for a screen reader. */
const OPEN = "Open";
const ACT = "Act";
const SHOW = "Show";
const HIDE = "Hide";
const COPY = "Copy";
const COPIED = "Copied";
const TURN_OFF = "Turn off";
const OR_REMOVE = "Or remove";
const SETTINGS = "Settings";
const TODAY = "Today";
const THIRTY_DAYS = "30 days";
const AUTO_COMMIT = "Auto-commit";
const RULES = "Rules";
const GIT = "Git";
const COMMANDS = "Commands";
/** The link to the timer that runs an auto-commit, on the Services page. */
const SERVICES = "Services";
const SETTINGS_LINK = "Settings › repo";
const ADD = "Add";
const ADD_A_PIECE = "Add a piece";
const REFRESH = "Refresh";
const TURN_ON = "Turn on";
const CANCEL = "Cancel";
const WRITES = "Writes";
const THEN = "Then";
const LEAVES = "Leaves";
/** `Add a piece` with every offered piece already in the repo. */
const NONE_TO_ADD = "Every piece offered is here already.";
const ADD_A_REPO = "Add a repo";
/** The empty table's line. */
const NO_REPO = "No repo has a hook yet.";
const FOLDER = "Folder";
/** How long after typing stops the folder's plan is read, in milliseconds. */
const FOLDER_MS = 400;
/** How long a `Copy` reads `Copied`, in milliseconds. */
const COPIED_MS = 1500;

/** Sets each attribute of a map on the element it is bound to, and removes each one whose
 * value is null. */
class Attributes extends Directive {
  constructor(part: PartInfo) {
    super(part);
    if (part.type !== PartType.ELEMENT) throw new Error("attributes() binds to an element");
  }

  render(_values: Record<string, string | null>): unknown {
    return noChange;
  }

  update(part: ElementPart, [values]: [Record<string, string | null>]): unknown {
    for (const [name, value] of Object.entries(values)) {
      if (value === null) part.element.removeAttribute(name);
      else if (part.element.getAttribute(name) !== value) part.element.setAttribute(name, value);
    }
    return noChange;
  }
}
const attributes = directive(Attributes);

const flag = (on: boolean): string | null => (on ? "" : null);

const STYLES = css`
  :host { display: block; min-width: 0; color: var(--moxi-text); font-family: var(--moxi-font-sans); font-size: 14px;
          line-height: 20px; }
  /* The accent is the focus ring alone, drawn only on a focused piece. */
  * { box-sizing: border-box; outline-color: var(--moxi-accent); }
  p { margin: 0; overflow-wrap: anywhere; }
  button { font: inherit; color: inherit; background: none; border: 0; padding: 0; margin: 0; cursor: pointer;
           text-align: left; }
  button:disabled { cursor: not-allowed; color: var(--moxi-text-dim); }
  :focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: 2px; }
  code { font: 12px/18px var(--moxi-font-mono); color: var(--moxi-text); overflow-wrap: anywhere; }
  pre { font: 12px/18px var(--moxi-font-mono); color: var(--moxi-text); margin: 4px 0 2px; padding: 7px 10px;
        border: 1px solid var(--moxi-border); border-radius: 7px; white-space: pre-wrap; overflow-wrap: anywhere; }
  .d { color: var(--moxi-text-dim); }
  .h { font-weight: 600; }
  .sm { font-size: 13px; line-height: 18px; }
  .moxi-page { font-size: 14px; line-height: 20px; }
  .moxi-summary .moxi-state { vertical-align: baseline; }
  .moxi-summary moxi-ui-mark { margin-right: 6px; }

  p.state, p.foot { margin: 0 0 var(--moxi-space-5); padding: 0 2px; overflow-wrap: anywhere; }
  p.state.dim, p.foot { color: var(--moxi-text-dim); }
  .failure { margin-bottom: var(--moxi-space-5); }
  /* The last value kept while the repos can't be read: every word dim, the rows' own
     included, since each row draws its words in the text token. */
  .grps.kept { --moxi-text: var(--moxi-text-dim); color: var(--moxi-text-dim); }

  .line { display: flex; justify-content: space-between; align-items: baseline; gap: 14px; min-width: 0; }
  .line > :first-child { min-width: 0; overflow-wrap: anywhere; }
  .line > .r { flex: none; text-align: right; font-variant-numeric: tabular-nums; }
  .act { flex: none; font-size: 13px; line-height: 18px; color: var(--moxi-text-dim); }
  .act.on { color: var(--moxi-text); }

  /* What needs you: one box, the verdict first, each item under a hairline. */
  .needs { margin-bottom: var(--moxi-space-5); }
  .needs > .verdict, .needs > .prob, .needs > .folded, .needs > .end { padding: 12px 16px; }
  .needs > .verdict { display: flex; align-items: baseline; gap: 8px; }
  .needs > .verdict moxi-ui-mark { align-self: center; }
  .needs > .prob, .needs > .folded, .needs > .verdict + .end { border-top: 1px solid var(--moxi-border); }
  .needs > .end:empty { display: none; }
  .needs .prob .cf { margin-top: 8px; }
  .cmd { display: flex; justify-content: space-between; align-items: baseline; gap: 14px; }
  .cmd .lbl { margin-right: 8px; }

  .moxi-section-head h2 { scroll-margin-top: 8px; }
  .adder { margin-bottom: var(--moxi-space-3); padding: 4px 16px 10px; }
  /* The Repos table: Repo, Pieces, State, Latest and the act; Latest goes first in a box
     under 960 px, then Pieces; on the card, at 720 px and under, every cell shows. */
  .repos { --moxi-row-columns: minmax(0, 1.4fr) minmax(0, 2.2fr) minmax(0, 1.5fr) minmax(0, 2.2fr) 96px; }
  @media (min-width: 721px) {
    @container (max-width: 959px) {
      .repos { --moxi-row-columns: minmax(0, 1.4fr) minmax(0, 2.2fr) minmax(0, 1.5fr) 96px; }
      .repos .c-latest { display: none; }
      .repos .c-latest.history-latest { display: block; grid-column: 1 / -1; grid-row: 2; padding-top: 0; }
    }
    @container (max-width: 799px) {
      .repos { --moxi-row-columns: minmax(0, 1.4fr) minmax(0, 1.5fr) 96px; }
      .repos .c-pieces { display: none; }
    }
  }
  .repos .c-act { display: flex; justify-content: flex-end; }
  .repos [slot="cell"] .moxi-button { white-space: nowrap; }
  .repos .moxi-group { border-top: 1px solid var(--moxi-border); }
  .repos .moxi-labels + .moxi-group { border-top: 0; }
  .wide, .more-row { display: block; border-top: 1px solid var(--moxi-border); }
  .wide > div { padding: 4px 16px 12px; }
  .more-row > div { display: flex; justify-content: space-between; align-items: baseline; gap: 14px;
                    padding: 9px 12px; }
  moxi-ui-row[open] { background: var(--moxi-bg); }

  /* The opened repo: one labelled row each, the label dim at the left, an act at the
     right; a line's first phrase in the text's colour and the rest dim. */
  .det { min-width: 0; margin: 4px 0 3px; padding-top: 10px; border-top: 1px solid var(--moxi-border);
         font-size: 13px; line-height: 18px; cursor: auto; }
  .det .r { display: grid; grid-template-columns: 118px minmax(0, 1fr); padding: 3px 0; align-items: baseline; }
  .det .r > .k { color: var(--moxi-text-dim); }
  .det .r > .f { min-width: 0; }
  .det .line + .line, .det .f > .sub + .line { margin-top: 3px; }
  .det .sub { display: block; color: var(--moxi-text-dim); overflow-wrap: anywhere; }
  .det .tm { display: inline-block; min-width: 46px; font-variant-numeric: tabular-nums; }
  .det .history-top { display: flex; justify-content: space-between; gap: 14px; align-items: baseline; }
  .det .history-top > :first-child { flex: 1; min-width: 0; }
  .det .history-entry > .sub { padding-left: 46px; }
  .det .history-entry + .history-entry, .det .history-top + .history-entry { margin-top: 3px; }
  .det .history-day { padding-top: 6px; }
  .det .foot { display: flex; flex-wrap: wrap; gap: 4px 18px; padding: 9px 0 0 118px; }
  /* The foot: its two acts in the text's colour, its links dim. */
  .det .foot button { color: var(--moxi-text-dim); }
  .det .foot button.a { color: var(--moxi-text); }
  .det .cmds { padding: 6px 0 0 118px; }
  .det .cmds .cmd + .cmd { margin-top: 4px; }
  /* Turn off: the one block in the warning colour (ui's danger token), on its title, its
     rule, its commands and their Copy buttons alone; its other words keep the text's. */
  .off { margin: 6px 0 4px; padding: 8px 0 8px 12px; border-left: 2px solid var(--moxi-danger); }
  .off p + p, .off .cmd { margin-top: 4px; }
  .off .q { font-weight: 600; font-size: 14px; line-height: 20px; }
  .off .q, .off code, .off .act { color: var(--moxi-danger); }
  .said { padding-top: 10px; color: var(--moxi-text-dim); }
  .cmd .acts { flex: none; display: inline-flex; gap: 14px; }

  /* Pieces: one box, the count's line first, each piece under a hairline. */
  .pieces > .line, .pieces > .pc, .pieces > .said { padding: 12px 16px; }
  .pieces > .pc, .pieces > .said { border-top: 1px solid var(--moxi-border); }
  .pc .d.git { margin-left: 6px; }

  /* The acts in place: the question heavy, each line under its label, the button and
     Cancel; the answer under the question. No accent and no warning colour. */
  .cf { margin: 10px 0 4px; border-top: 1px solid var(--moxi-border); padding-top: 10px; }
  .wide .cf { margin-top: 0; border-top: 0; }
  .cf .q { font-weight: 600; padding-bottom: 4px; }
  .cf .cr { display: grid; grid-template-columns: 76px minmax(0, 1fr) auto; padding: 3px 0; align-items: baseline;
            font-size: 13px; line-height: 18px; }
  .det .cf .cr { grid-template-columns: 118px minmax(0, 1fr) auto; }
  .cf .cr > .k { color: var(--moxi-text-dim); }
  .cf .cr > .f { min-width: 0; overflow-wrap: anywhere; }
  .cf .cr > .x { padding-left: 18px; }
  .cf .cr .cmd { margin-top: 2px; }
  .cf .btns { display: flex; gap: 18px; align-items: center; padding: 10px 0 2px; }
  button.btn { color: var(--moxi-text); border: 1px solid var(--moxi-border-strong); border-radius: 7px; padding: 5px 13px; }
  button.btn:disabled { color: var(--moxi-text-dim); border-color: var(--moxi-border); }
  button.lnk { color: var(--moxi-text-dim); }
  .ans { padding: 2px 0; font-size: 13px; line-height: 18px; }
  /* Add a repo: at the top of Repos, in a box of its own. */
  .cf.add { border-top: 0; margin: 0; padding: 4px 0 0; }
  .cf .sub { display: block; color: var(--moxi-text-dim); overflow-wrap: anywhere; margin-top: 3px; }
  input.fld { font: 12px/18px var(--moxi-font-mono); color: var(--moxi-text); background: none; width: 250px;
              max-width: 100%; border: 1px solid var(--moxi-border-strong); border-radius: 7px; padding: 4px 9px; }
  .tick { display: inline-flex; align-items: baseline; gap: 6px; margin-right: 16px; white-space: nowrap; }
  button.sw { position: relative; flex: none; width: 23px; height: 13px; border-radius: 7px; align-self: center;
              border: 1px solid var(--moxi-text-dim); }
  button.sw::after { content: ""; position: absolute; top: 2px; left: 2px; width: 7px; height: 7px; border-radius: 50%;
                     background: var(--moxi-text-dim); }
  button.sw[aria-checked="true"] { background: var(--moxi-text); border-color: var(--moxi-text); }
  button.sw[aria-checked="true"]::after { left: 12px; background: var(--moxi-bg); }
  .ans > * + * { margin-top: 3px; }

  @media (max-width: 720px) {
    .det .r { grid-template-columns: minmax(0, 1fr); }
    .det .foot, .det .cmds { padding-left: 0; }
    .det .cf .cr { grid-template-columns: 76px minmax(0, 1fr) auto; }
    .needs > .verdict, .needs > .prob, .needs > .folded, .needs > .end { padding: 10px 12px; }
    .pieces > .line, .pieces > .pc, .pieces > .said { padding: 10px 12px; }
    .wide > div { padding: 4px 12px 12px; }
    .repos .c-act { justify-content: flex-start; padding-top: 6px; }
  }
`;

/** An act in place: its confirm, drawn from the plan read as it opens, then its answer. */
interface Acting {
  act: Act;
  /** The repo's root, or the folder typed in `Add a repo`. */
  root: string;
  /** The pieces picked or turned on, by id. */
  picked: string[];
  /** Where it is drawn: `foot:<root>` under an opened repo's foot, `item:<key>` under an
   * item in `Hooks`, `row:<root>` under a closed row, or `add` in `Add a repo`. */
  at: string;
  /** The repo's name in its question. */
  repo: string;
  plan: Plan | null;
  /** Why the plan can't be read. */
  failed: string | null;
  /** From press to answer. */
  sending: boolean;
  /** The answer's outcome once answered, `unread` when no readable answer came. */
  outcome: string | null;
  answer: AnswerView | null;
}

/** Where an act goes when the place it opened at is no longer drawn: `Hooks`' foot. */
const HOOKS_END = "hooks";

/** What the page draws from one value: the items and verdict, the rows and `Pieces`. */
interface Drawn {
  value: Repos;
  items: Item[];
  verdict: Verdict;
  repos: ReposView;
  pieces: PiecesView;
}

interface PastRead {
  today: string | null;
  data?: EarlierHistory;
}

export class RepoPage extends LitElement {
  static styles = [kitStyles, STYLES];

  static properties = {
    route: { type: String },
  };

  route = "";

  #feed: Feed | null = null;
  /** The drawing of the value last read, made once per value. */
  #drawn: Drawn | null = null;
  /** The route given, opened once the repos are read; null once it is. */
  #pending: Address | null = null;
  /** The key (root) of the repo that is open. */
  #open: string | null = null;
  /** The open repo's `Add a piece` list is shown. */
  #openAdd = false;
  /** `Add a repo` is open. */
  #adding = false;
  /** `Add a repo`'s folder, as typed. */
  #folder = "";
  /** The pieces switched on in `Add a repo`, in run order. */
  #addPicked: string[] = [];
  /** `Pieces` is shown. */
  #piecesShown = false;
  /** The warnings folded under the verdict are shown. */
  #foldShown = false;
  /** Every project of the `No hooks` group is shown, past the first five. */
  #noHooksAll = false;
  /** The items whose record's whole text is shown, by item key. */
  #recordsShown = new Set<string>();
  /** The pieces whose settings are shown, by `<root>\n<id>`. */
  #settingsShown = new Set<string>();
  /** The opened repo's `Rules` lines are shown. */
  #rulesShown = false;
  /** The opened repo's `Commands` are shown. */
  #commandsShown = false;
  /** The piece whose `Turn off` block is open, as `<root>\n<id>`. */
  #turnOff: string | null = null;
  /** The open repo's earlier days are fetched when their control is pressed. */
  #past: PastRead | null = null;
  /** The act open in place, or null. */
  #acting: Acting | null = null;
  /** The pieces picked in the open repo's `Add a piece`, in run order. */
  #picked: string[] = [];
  /** An address that named no repo: the dim line at the foot. */
  #unknown: string | null = null;
  /** The opened row takes the view once drawn. */
  #scrollTo = false;
  /** Which `Copy` reads `Copied`. */
  #copied: string | null = null;
  /** The first read's wait, for its `Reading…`. */
  #waited = new WaitClock(READING_AFTER_MS);
  #refreshTimer: ReturnType<typeof setInterval> | undefined;
  #copyTimer: ReturnType<typeof setTimeout> | undefined;
  /** Cancels the typed folder's plan read waiting to be sent. */
  #cancelFolder = (): void => {};

  #shown = (): void => {
    if (document.visibilityState === "visible") void this.#feed?.refresh();
  };

  connectedCallback(): void {
    super.connectedCallback();
    this.#waited.start(() => this.requestUpdate());
    this.#pending = parseRoute(this.route);
    this.#feed = new Feed(() => api("repo", "api/repos"), () => this.#read());
    void this.#feed.refresh();
    this.#refreshTimer = setInterval(() => {
      if (document.visibilityState === "visible") void this.#feed?.refresh();
    }, REFRESH_MS);
    document.addEventListener("visibilitychange", this.#shown);
  }

  disconnectedCallback(): void {
    super.disconnectedCallback();
    this.#feed?.close();
    this.#feed = null;
    this.#past = null;
    this.#waited.stop();
    clearInterval(this.#refreshTimer);
    clearTimeout(this.#copyTimer);
    this.#cancelFolder();
    document.removeEventListener("visibilitychange", this.#shown);
  }

  protected willUpdate(changed: Map<PropertyKey, unknown>): void {
    if (changed.has("route") && this.isConnected) {
      this.#pending = parseRoute(this.route);
      this.#openPending();
    }
  }

  protected updated(): void {
    if (!this.#scrollTo) return;
    this.#scrollTo = false;
    this.renderRoot.querySelector("moxi-ui-row[open]")?.scrollIntoView({ block: "nearest" });
  }

  /** The repos were read: an open repo no longer listed closes, and a route given before
   * they were read is opened. */
  #read(): void {
    const drawn = this.#drawing();
    if (this.#past !== null && this.#past.today !== drawn?.value.today) this.#past = null;
    if (drawn !== null && this.#feed?.failure === null && this.#open !== null
        && !drawn.repos.rows.some((row) => row.key === this.#open && row.repo !== null)) {
      this.#close();
      this.#write();
    }
    this.#openPending();
    this.requestUpdate();
  }

  /** The drawing of the value last read, or null before one is read. */
  #drawing(): Drawn | null {
    const value = this.#feed?.value ?? null;
    if (value === null || value.state !== "up") return null;
    if (this.#drawn?.value === value) return this.#drawn;
    const home = value.home;
    const items = itemsOf(value, { home, times });
    this.#drawn = { value, items, verdict: verdict(items, value.repos), repos: reposView(value, { home, times }),
                    pieces: piecesView(value) };
    return this.#drawn;
  }

  // -- the address -------------------------------------------------------------------------

  /** What is open, as an address. */
  #address(): Address {
    if (this.#open !== null) {
      const row = this.#drawing()?.repos.rows.find((one) => one.key === this.#open);
      if (row !== undefined) return rowAddress(row, this.#openAdd);
    }
    if (this.#adding) return { piece: "add" };
    return this.#piecesShown ? { piece: "pieces" } : NOTHING_OPEN;
  }

  /** Puts what is open in the browser's address, rewriting the entry the page is on. */
  #write(): void {
    const path = pathToWrite(this.#address(), location.pathname);
    if (path !== null) history.replaceState(history.state, "", path);
  }

  /** Opens the route given, once the repos are read. */
  #openPending(): void {
    const address = this.#pending;
    const drawn = this.#drawing();
    if (address === null || drawn === null || this.#feed?.failure !== null) return;
    this.#pending = null;
    this.#unknown = null;
    this.#close();
    if (address.piece === "pieces") this.#piecesShown = true;
    else if (address.piece === "add") this.#adding = true;
    else if (address.piece !== "list") {
      const row = rowNamed(address, drawn.repos.rows, drawn.value.home);
      if (row === null) this.#unknown = noSuchRepo(address);
      else {
        this.#open = row.key;
        this.#openAdd = address.piece === "repo-add";
        this.#scrollTo = true;
      }
    }
    this.#write();
    this.requestUpdate();
  }

  /** Nothing is open. */
  #close(): void {
    this.#open = null;
    this.#rulesShown = false;
    this.#commandsShown = false;
    this.#turnOff = null;
    this.#past = null;
    this.#openAdd = false;
    this.#picked = [];
    this.#acting = null;
    this.#adding = false;
    this.#folder = "";
    this.#addPicked = [];
    this.#cancelFolder();
    this.#piecesShown = false;
  }

  /** `Open` or `Close`, or the row's own lines: the repo opens, or closes, and the address
   * says so. */
  #toggle(row: RowView): void {
    const open = this.#open === row.key;
    this.#close();
    if (!open) this.#open = row.key;
    this.#unknown = null;
    this.#write();
    this.requestUpdate();
  }

  /** A row's `Add` on a repo in the list with no piece: the repo opens with `Add a piece`
   * open, and the address says so. */
  #openAddList(row: RowView): void {
    this.#close();
    this.#open = row.key;
    this.#openAdd = true;
    this.#unknown = null;
    this.#write();
    this.requestUpdate();
  }

  /** `Show` or `Hide` on `Pieces`. */
  #togglePieces(): void {
    const shown = this.#piecesShown;
    this.#close();
    this.#piecesShown = !shown;
    this.#unknown = null;
    this.#write();
    this.requestUpdate();
  }

  // -- copying -----------------------------------------------------------------------------

  /** Puts `text` on the clipboard; the `Copy` named `what` then reads `Copied` for a while. */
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

  // -- the acts in place -------------------------------------------------------------------

  /** Opens an act's confirm at `at` and reads its plan. */
  #startAct(act: Act, root: string, picked: string[], at: string, repo: string): void {
    const acting: Acting = {
      act, root, picked, at, repo, plan: null, failed: null, sending: false, outcome: null, answer: null,
    };
    this.#acting = acting;
    if (act !== "add") this.#picked = [];
    void this.#readPlan(acting);
    this.requestUpdate();
  }

  /** An act on a closed row or an item: whatever is open closes first. */
  #startOutside(act: Act, root: string, at: string, repo: string): void {
    this.#close();
    this.#unknown = null;
    this.#write();
    this.#startAct(act, root, [], at, repo);
  }

  async #readPlan(acting: Acting): Promise<void> {
    const result = await api("repo", planPath(acting.act, acting.root, acting.picked));
    if (this.#acting !== acting) return;
    const planned = result.status === 200 ? parsePlanned(result.data) : null;
    if (planned === null) acting.failed = planFailWords({ status: result.status });
    else if (planned.plan === null) acting.failed = planFailWords({ detail: planned.detail ?? SERVER_ERROR });
    else acting.plan = planned.plan;
    this.requestUpdate();
  }

  /** Sends the act with the digest of the plan its confirm drew, and the pieces that plan
   * writes, and draws the answer. An answer that reads the repos again waits for that read,
   * so what the act changed above the confirm moves it before the answer and any new
   * button show, not while the user presses that button. */
  async #send(acting: Acting): Promise<void> {
    const plan = acting.plan;
    if (plan === null || plan.digest === null || acting.sending) return;
    acting.sending = true;
    this.requestUpdate();
    const request = actRequest(acting.act, acting.root, sentPieces(plan, acting.picked), plan.digest);
    const result = await api("repo", request.path, request.body);
    const answer = result.status === 200 ? parseAnswer(result.data) : null;
    const value = this.#feed?.value ?? null;
    const view = answer === null ? transportView(result.status) : answerView(answer, {
      home: value?.home ?? null, command: refreshCommand(value?.repos.find((repo) => repo.root === acting.root)),
    });
    if (view.reread) await this.#feed?.refresh();
    if (this.#acting !== acting) return;
    acting.sending = false;
    acting.outcome = answer?.outcome ?? "unread";
    acting.answer = view;
    if (view.plan !== null) acting.plan = view.plan;
    else if (acting.act === "add") this.#picked = [];
    this.requestUpdate();
  }

  /** `Cancel`, or `Close` under an answer: the act closes, and its picks with it. */
  #cancel(acting: Acting): void {
    if (this.#acting !== acting) return;
    if (acting.at === "add") {
      this.#toggleAdding(null);
      return;
    }
    this.#acting = null;
    if (acting.act === "add") this.#picked = [];
    this.requestUpdate();
  }

  /** `Add a piece` at an opened repo's foot: its list shows or folds, and the address
   * says so. */
  #toggleAddList(): void {
    this.#openAdd = !this.#openAdd;
    this.#picked = [];
    if (this.#acting?.act === "add") this.#acting = null;
    this.#write();
    this.requestUpdate();
  }

  /** `Add` or `Picked` in `Add a piece`: the confirm is read again for what is picked. */
  #pick(row: RowView, id: string, order: readonly string[]): void {
    const picked = new Set(this.#picked);
    if (picked.has(id)) picked.delete(id);
    else picked.add(id);
    this.#picked = order.filter((one) => picked.has(one));
    if (this.#picked.length === 0) {
      if (this.#acting?.act === "add") this.#acting = null;
      this.requestUpdate();
      return;
    }
    this.#startAct("add", row.key, this.#picked, `foot:${row.key}`, row.name);
  }

  /** `Add a repo` under the `Repos` label, or a project's `Add` on the `No hooks:` line
   * (`folder` its root): the panel opens, with the folder filled and its plan read when
   * one is given; pressed again with none, it closes. */
  #toggleAdding(folder: string | null): void {
    const open = this.#adding;
    this.#close();
    this.#unknown = null;
    if (!open || folder !== null) {
      this.#adding = true;
      if (folder !== null) {
        this.#folder = folder;
        this.#planFolder();
      }
    }
    this.#write();
    this.requestUpdate();
  }

  /** The folder typed: its plan is read once typing stops for a while. Until then no plan
   * is drawn, so the button never sends a plan for a folder the field no longer names. The
   * page root counts the plan's read as out from the keystroke. */
  #typed(text: string): void {
    this.#folder = text;
    if (this.#acting?.at === "add") this.#acting = null;
    this.#cancelFolder();
    this.#cancelFolder = readLater(() => this.#planFolder(), FOLDER_MS);
    this.requestUpdate();
  }

  /** A piece switched on or off in `Add a repo`: the plan is read again. */
  #switchPiece(id: string, order: readonly string[]): void {
    const picked = new Set(this.#addPicked);
    if (picked.has(id)) picked.delete(id);
    else picked.add(id);
    this.#addPicked = order.filter((one) => picked.has(one));
    this.#cancelFolder();
    this.#planFolder();
  }

  /** Reads the plan of adding the folder typed with the pieces switched on. */
  #planFolder(): void {
    if (!this.#adding) return;
    const folder = this.#folder.trim();
    if (folder === "") {
      if (this.#acting?.at === "add") this.#acting = null;
      this.requestUpdate();
      return;
    }
    this.#startAct("add-repo", folder, this.#addPicked, "add", folder);
  }

  /** Where the open act is drawn: where it opened while that is drawn, else `Hooks`' foot. */
  #placeOf(acting: Acting, drawn: Drawn): string {
    const at = acting.at;
    if (at === "add") return this.#adding ? at : HOOKS_END;  // drawn by `Add a repo` itself
    if (at.startsWith("foot:")) return this.#open === at.slice(5) ? at : HOOKS_END;
    if (at.startsWith("row:")) {
      const key = at.slice(4);
      return this.#open !== key && drawn.repos.rows.some((row) => row.key === key) ? at : HOOKS_END;
    }
    const key = at.slice(5);
    const v = drawn.verdict;
    const drawnItems = this.#foldShown ? [...v.shown, ...v.folded] : v.shown;
    return drawnItems.some((item) => itemKey(item) === key) ? at : HOOKS_END;
  }

  // -- drawing -----------------------------------------------------------------------------

  render() {
    const feed = this.#feed;
    if (feed === null) return nothing;
    const state = pageState(feed, this.#waited.waitedMs());
    if (state.state === "gone") return nothing;
    const drawn = state.drawn ? this.#drawing() : null;
    return html`<section class="moxi-page" data-part="page" data-state=${state.state}>
      ${this.#header(drawn, feed.now(), state.acts)}
      ${state.state === "loading" && state.line !== null
        ? html`<p class="state dim" data-line="reading" role="status">${state.line}</p>` : nothing}
      ${state.state === "down" ? failure(state.line ?? "", "failed") : nothing}
      ${state.state === "error" ? failure(state.line ?? "", "error") : nothing}
      ${drawn !== null ? html`<div class=${state.acts ? "grps" : "grps kept"}>
        ${this.#hooks(drawn, state.acts)}${this.#repos(drawn, state.acts)}${this.#pieces(drawn, state.acts)}
      </div>` : nothing}
      ${this.#unknown !== null && state.acts ? html`<p class="foot" data-line="unknown">${this.#unknown}</p>` : nothing}
    </section>`;
  }

  /** The header: the title, the summary line once the repos are read, and `Add a repo` at
   * the right while acts are offered. */
  #header(drawn: Drawn | null, now: number | null, acts: boolean) {
    const summary = drawn === null ? null : headerOf(drawn.verdict, drawn.value.repos);
    return html`<header class="moxi-header">
      <div><h1 class="moxi-title">${TITLE}</h1>${summary !== null ? html`<p class="moxi-summary" data-line="summary">${
        summary.done ? html`<moxi-ui-mark plain state="done"></moxi-ui-mark>` : nothing}${counts(summary.text)}${now !== null
        ? html` · <span data-line="read">read ${times.clock(now)}</span>` : nothing}</p>` : nothing}</div>
      ${acts ? html`<div class="moxi-header-acts"><button type="button" class="moxi-button" data-action="add-repo"
        aria-expanded=${this.#adding ? "true" : "false"} @click=${() => this.#toggleAdding(null)}><moxi-ui-icon
        name="add"></moxi-ui-icon>${ADD_A_REPO}</button></div>` : nothing}
    </header>`;
  }

  // -- Hooks -------------------------------------------------------------------------------

  /** What needs you: one box, while anything needs the user or warns, with the verdict
   * first and every item under it; with no item, only an act whose place is gone, in a box
   * of its own. */
  #hooks(drawn: Drawn, acts: boolean) {
    const v = drawn.verdict;
    const end = this.#actAt(HOOKS_END, drawn, acts);
    if (v.needs + v.warnings === 0) {
      return end === nothing ? nothing : html`<section class="moxi-box needs" data-group="hooks" aria-label=${HOOKS}>
        <div class="end">${end}</div></section>`;
    }
    const folded = foldedLine(v);
    return html`<section class="moxi-box needs" data-group="hooks" aria-labelledby="hooks-verdict">
      <h2 class="moxi-visually-hidden">${HOOKS}</h2>
      <p class="verdict" id="hooks-verdict" data-line="verdict">${v.heavy ? html`<moxi-ui-mark plain state="yours"></moxi-ui-mark>`
        : nothing}<span><span class=${v.heavy ? "moxi-need" : ""}>${v.head}</span>${v.rest === null ? nothing
        : v.heavy ? html`<span class="moxi-need">${v.rest}</span>` : html` <span class="d">${v.rest}</span>`}</span></p>
      ${repeat(v.shown, (item) => itemKey(item), (item) => this.#item(item, drawn, acts))}
      ${folded !== null ? html`<div class="line folded" data-line="folded"><span class="d">${folded}</span><button type="button"
        class="act on" data-action="show-warnings" aria-expanded=${this.#foldShown ? "true" : "false"}
        @click=${() => { this.#foldShown = !this.#foldShown; this.requestUpdate(); }}>${this.#foldShown ? HIDE : SHOW}</button></div>
        ${this.#foldShown ? repeat(v.folded, (item) => itemKey(item), (item) => this.#item(item, drawn, acts))
          : nothing}` : nothing}
      ${end === nothing ? nothing : html`<div class="end">${end}</div>`}
    </section>`;
  }

  /** One item in three lines: the title and its time, the dim line with `Show` for its
   * record, and the fix. */
  #item(item: Item, drawn: Drawn, acts: boolean) {
    const key = itemKey(item);
    const today = drawn.value.today;
    const need = item.weight === "need";
    const time = timeWords(item, today, times);
    const record = item.record;
    const shown = record !== null && this.#recordsShown.has(key);
    return html`<div class="prob" data-item=${item.source} data-weight=${item.weight} data-repo=${item.repo.root}>
      <div class="line"><span class=${need ? "h" : ""} data-line="title">${item.title}</span>${time !== null
        ? html`<span class="r ${need ? "h" : "d"}" data-line="time">${time}</span>` : nothing}</div>
      ${item.dim.length > 0 || record !== null ? html`<div class="line sm"><span class="d" data-line="dim">${
        item.dim.join(" · ")}</span>${record !== null ? html`<button type="button" class="act" data-action="show-record"
        aria-expanded=${shown ? "true" : "false"} @click=${() => this.#toggleRecord(key)}>${shown ? HIDE : SHOW}</button>`
        : nothing}</div>` : nothing}
      ${shown && record !== null ? recordText(record) : nothing}
      ${this.#fix(item, key, acts)}
      ${this.#actAt(`item:${key}`, drawn, acts)}
    </div>`;
  }

  /** An item's fix: a label over a command with `Copy`, one sentence, or the `Refresh`
   * act, which opens its confirm under the item. */
  #fix(item: Item, key: string, acts: boolean) {
    const fix = item.fix;
    if (fix === null) return nothing;
    const refreshing = this.#acting !== null && this.#acting.at === `item:${key}`;
    const refresh = fix.refresh && acts ? html`<button type="button" class="act ${refreshing ? "on" : ""}"
      data-action="refresh" @click=${() => this.#startOutside("refresh", item.repo.root, `item:${key}`, item.name)}>${
      REFRESH}</button>` : nothing;
    if (fix.text === null) return fix.refresh ? html`<div class="line sm" data-line="fix"><span></span>${refresh}</div>` : nothing;
    if (fix.copy === null) return html`<div class="line sm" data-line="fix"><span>${fix.text}</span>${refresh}</div>`;
    return html`<div class="cmd sm" data-line="fix"><span>${fix.label !== null
      ? html`<span class="d lbl">${fix.label}</span>` : nothing}<code>${fix.text}</code></span><span class="acts">${
      this.#copyButton(`item:${key}`, fix.copy)}${refresh}</span></div>`;
  }

  #toggleRecord(key: string): void {
    if (this.#recordsShown.has(key)) this.#recordsShown.delete(key);
    else this.#recordsShown.add(key);
    this.requestUpdate();
  }

  // -- Repos -------------------------------------------------------------------------------

  /** `Repos`: `Add a repo` when open, then one box with the table, or the empty state with
   * no repo and no project. */
  #repos(drawn: Drawn, acts: boolean) {
    const view = drawn.repos;
    const noHooks = view.noHooks;
    const empty = view.rows.length === 0 && noHooks === null;
    return html`<section class="moxi-section" data-group="repos" aria-labelledby="repos-head">
      <div class="moxi-section-head"><h2 id="repos-head"><moxi-ui-icon name="project"></moxi-ui-icon>${REPOS}</h2>${
        empty ? nothing : html`<span class="moxi-chip moxi-count" data-line="count">${view.rows.length}</span>`}</div>
      ${this.#adding && acts ? html`<div class="moxi-box adder">${this.#adder(drawn, acts)}</div>` : nothing}
      ${empty ? html`<moxi-ui-empty icon="hook" line=${NO_REPO} data-line="empty">${acts ? html`<button type="button"
          slot="act" class="moxi-button" data-action="add-repo" aria-expanded=${this.#adding ? "true" : "false"}
          @click=${() => this.#toggleAdding(null)}><moxi-ui-icon name="add"></moxi-ui-icon>${ADD_A_REPO}</button>` : nothing}
        </moxi-ui-empty>`
        : html`<div class="moxi-box"><div class="moxi-table repos" role="table" aria-labelledby="repos-head">
          <div class="moxi-labels" role="row">${COLUMNS.map((column) => html`<div role="columnheader"
            class="c-${column.key}">${column.label !== "" ? column.label
            : html`<span class="moxi-visually-hidden">${ACT}</span>`}</div>`)}<div role="columnheader"><span
            class="moxi-visually-hidden">${OPEN}</span></div></div>
          ${repeat(view.rows, (row) => row.key, (row) => this.#row(row, drawn, acts))}
          ${noHooks !== null ? this.#noHooks(noHooks, drawn, acts) : nothing}
        </div></div>`}
    </section>`;
  }

  /** The `No hooks` group: its heading row with the count, a row per project with its Add
   * (which opens `Add a repo` with the project's root filled), and past five the line of
   * how many more with `Show`. */
  #noHooks(noHooks: NoHooks, drawn: Drawn, acts: boolean) {
    const shown = noHooksShown(noHooks, { all: this.#noHooksAll });
    return html`<div class="moxi-group" role="row" data-line="no-hooks"><div role="cell"><moxi-ui-icon
        name="project"></moxi-ui-icon>${noHooks.label}<span class="moxi-chip moxi-count">${noHooks.rows.length}</span></div></div>
      ${repeat(shown.rows, (row) => row.key, (row) => this.#row(row, drawn, acts, {
        add: () => this.#toggleAdding(homeForm(row.key, drawn.value.home)) }))}
      ${shown.more !== null ? html`<div class="more-row" role="row" data-line="no-hooks-more"><div role="cell"><span
        class="d">${shown.more}</span><button type="button" class="act on" data-action="show-no-hooks"
        aria-expanded=${this.#noHooksAll ? "true" : "false"}
        @click=${() => { this.#noHooksAll = !this.#noHooksAll; this.requestUpdate(); }}>${
        this.#noHooksAll ? HIDE : SHOW}</button></div></div>` : nothing}`;
  }

  /** One row of the table: its cells, the problem line, and what it opens; a confirm opened
   * under the closed row follows it as a row of one cell. `add` is what a project's Add in
   * the `No hooks` group does. */
  #row(row: RowView, drawn: Drawn, acts: boolean, { add }: { add?: () => void } = {}) {
    const open = acts && this.#open === row.key;
    const values = {
      layout: "table", name: row.name, note: row.note, toggles: flag(acts && row.open), open: flag(open),
    };
    const rowAct = this.#acting !== null && this.#acting.at === `row:${row.key}` ? this.#acting.act : null;
    const confirm = this.#actAt(`row:${row.key}`, drawn, acts);
    const state = row.state;
    return html`<moxi-ui-row data-key=${row.key} ${attributes(values)}
        @moxi-row-toggle=${() => { if (acts && row.open) this.#toggle(row); }}>
      <div slot="cell" role="cell" class="c-repo"><span class=${state.need ? "moxi-need" : ""}>${row.name}</span></div>
      <div slot="cell" role="cell" class="c-pieces" data-label="Pieces">${row.where}</div>
      <div slot="cell" role="cell" class="c-state" data-label="State"><span class="moxi-state"><moxi-ui-mark plain
        state=${state.mark}></moxi-ui-mark><span class=${state.need ? "moxi-need" : ""} data-line="state">${
        state.words}</span></span></div>
      <div slot="cell" role="cell" class="c-latest ${row.hasHistoryNews ? "history-latest" : ""}"
        data-label="Latest">${row.latest ?? ""}</div>
      <div slot="cell" role="cell" class="c-act">${acts && !open && row.refresh ? html`<button type="button"
        class="moxi-button moxi-small ${rowAct === "refresh" ? "on" : ""}" data-action="refresh"
        @click=${() => this.#startOutside("refresh", row.key, `row:${row.key}`, row.name)}>${REFRESH}</button>`
        : acts && !open && row.add ? html`<button type="button" class="moxi-button moxi-small" data-action="add"
          data-project=${row.unindexed?.project ?? nothing} @click=${() => (add !== undefined ? add()
            : this.#startOutside("add-repo", row.key, `row:${row.key}`, row.name))}>${ADD}</button>`
        : acts && !open && row.addPiece ? html`<button type="button" class="moxi-button moxi-small" data-action="add"
          @click=${() => this.#openAddList(row)}>${ADD}</button>` : nothing}</div>
      ${open && row.repo !== null ? this.#opened(row, drawn) : nothing}
    </moxi-ui-row>${confirm === nothing ? nothing : html`<div class="wide" role="row" data-confirm=${row.key}><div
      role="cell">${confirm}</div></div>`}`;
  }

  // -- the opened repo ---------------------------------------------------------------------

  #opened(row: RowView, drawn: Drawn) {
    const repo = row.repo;
    if (repo === null) return nothing;
    const value = drawn.value;
    const view = openedView(repo, row.items, value.offered, { home: value.home, today: value.today, times });
    return html`<div class="det" data-part="opened">
      ${view.events.map((one) => this.#event(row, one, drawn))}
      ${this.#history(row, view, value.today)}
      ${view.autos.length > 0 ? html`<div class="r" data-part="auto-commit"><span class="k">${AUTO_COMMIT}</span>
        <div class="f">${view.autos.map((auto) => this.#auto(row, auto))}</div></div>` : nothing}
      ${view.rules !== null ? this.#rules(view.rules) : nothing}
      <div class="r" data-part="git"><span class="k">${GIT}</span><div class="f"><span data-line="git">${view.git}</span>
        ${view.moved !== null ? html`<span class="sub" data-line="moved">${view.moved}</span>` : nothing}</div></div>
      ${this.#foot(row, view, drawn)}
    </div>`;
  }

  async #toggleHistory(row: RowView, today: string | null): Promise<void> {
    if (this.#past !== null) {
      this.#past = null;
      this.requestUpdate();
      return;
    }
    const read: PastRead = { today };
    this.#past = read;
    this.requestUpdate();
    const query = new URLSearchParams({ root: row.key });
    const result = await api("repo", `api/history?${query}`);
    if (this.#past !== read) return;
    const data = result.status === 200 ? parseHistory(result.data) : null;
    if (data === null) this.#past = null;
    else read.data = data;
    this.requestUpdate();
  }

  #history(row: RowView, view: OpenedView, today: string | null) {
    const history = row.repo?.history;
    const fullAt = history?.full_at ?? null;
    const full = fullAt !== null;
    const hasToday = view.today.length > 0 || full || history?.more === true;
    const earlier = history?.earlier === true;
    if (!hasToday && !earlier) return nothing;
    const [first, ...rest] = view.today;
    const fullNote = full ? fullWords(fullAt, today, today, times) : null;
    const lead = fullNote !== null ? html`<p class="d">${view.today.length > 0 ? fullNote
      : `${fullNote[0].toUpperCase()}${fullNote.slice(1)}, so today's refusals may be missing`}</p>`
      : first === undefined ? nothing : this.#todayLine(row, first);
    const lines = full ? view.today : rest;
    const show = this.#past !== null;
    return html`<div class="r" data-part=${hasToday ? "today" : "history"}>
      <span class="k">${hasToday ? TODAY : THIRTY_DAYS}</span><div class="f">
        <div class="history-top"><div>${lead}</div>${earlier ? html`<button type="button" class="act"
          data-action="history" aria-expanded=${show ? "true" : "false"} @click=${() => void this.#toggleHistory(row, today)}>
          ${hasToday ? THIRTY_DAYS : show ? HIDE : SHOW}</button>` : nothing}</div>
        ${lines.map((line) => this.#todayLine(row, line))}
        ${history?.more ? html`<p class="d">${OLDER}</p>` : nothing}
        ${earlier && this.#past?.data !== undefined ? this.#earlierHistory(row, this.#past.data, today) : nothing}
      </div>
    </div>`;
  }

  #earlierHistory(row: RowView, history: EarlierHistory, today: string | null) {
    const pieces = history.days.flatMap((day) => day.entries.map((entry) => ({ id: entry.piece })));
    const names = shownNames([...(row.repo?.pieces ?? []), ...pieces]);
    return html`<div data-part="earlier-history">${history.days.map((day) => html`
      <div class="history-day"><p>${times.date(day.day)}${day.full_at !== null ? html`<span class="d">
        · ${fullWords(day.full_at, day.day, today, times)}</span>` : nothing}</p>
        ${day.entries.map((entry) => this.#historyLine(historyLine(entry, day.full_at !== null, names, times)))}
      </div>`)}
      ${history.more ? html`<p class="d">${OLDER}</p>` : nothing}</div>`;
  }

  #event(row: RowView, one: EventView, drawn: Drawn) {
    return html`<div class="r" data-event=${one.event}><span class="k">${one.label}</span><div class="f">
      ${one.pieces.map((line) => this.#pieceLine(row, line, drawn))}
      ${one.chain !== null ? html`<span class="sub" data-line="chain">${one.chain}</span>` : nothing}
      ${one.own !== null ? html`<span class="sub" data-line="own">${one.own}</span>` : nothing}
    </div></div>`;
  }

  #pieceLine(row: RowView, line: PieceLine, drawn: Drawn) {
    const key = `${row.key}\n${line.piece.id}`;
    const [head, ...rest] = line.text.split(" · ");
    const settingsShown = this.#settingsShown.has(key);
    const offOpen = this.#turnOff === key;
    return html`<div data-piece=${line.piece.id}>
      <div class="line"><span><span data-line="piece">${head}</span>${rest.length > 0
        ? html`<span class="d"> · ${rest.join(" · ")}</span>` : nothing}</span>${line.act === "turn-off"
        ? html`<button type="button" class="act ${offOpen ? "on" : ""}" data-action="turn-off"
          aria-expanded=${offOpen ? "true" : "false"} @click=${() => this.#toggleTurnOff(key)}>${TURN_OFF}</button>`
        : line.act === "turn-on" ? html`<button type="button" class="act ${this.#turningOn(row, line) ? "on" : ""}"
          data-action="turn-on" @click=${() => this.#startAct("enable", row.key, [line.piece.id], `foot:${row.key}`,
                                                              row.name)}>${TURN_ON}</button>`
        : nothing}</div>
      ${line.settings.length > 0 && line.tucked ? html`<div class="line"><span class="d">${SETTINGS}</span><button
        type="button" class="act" data-action="show-settings" aria-expanded=${settingsShown ? "true" : "false"}
        @click=${() => this.#toggleIn(this.#settingsShown, key)}>${settingsShown ? HIDE : SHOW}</button></div>` : nothing}
      ${line.settings.length > 0 && (!line.tucked || settingsShown)
        ? line.settings.map((setting) => html`<span class="sub" data-line="setting">${setting}</span>`) : nothing}
      ${offOpen ? this.#turnOffBlock(row, line, drawn) : nothing}
    </div>`;
  }

  #turnOffBlock(row: RowView, line: PieceLine, drawn: Drawn) {
    if (row.repo === null) return nothing;
    const view = turnOffView(line, row.repo, drawn.value.offered, drawn.value.home, times);
    const key = `${row.key}\n${line.piece.id}`;
    return html`<div class="off" data-part="turn-off">
      <p class="q">${view.title}</p>
      ${view.stops !== null ? html`<p>${view.stops}</p>` : nothing}
      ${view.refusals !== null ? html`<p>${view.refusals}</p>` : nothing}
      <p>${view.stays}</p>
      ${this.#command(TURN_OFF, view.toggle, `off:${key}`)}
      ${this.#command(OR_REMOVE, view.remove, `remove:${key}`)}
      <p data-line="note">${view.note}</p>
    </div>`;
  }

  /** A command with its label and `Copy`. */
  #command(label: string, command: Command, what: string) {
    return html`<div class="cmd" data-line="command"><span><span class="lbl">${label}</span> <code>${command.command}</code></span>${
      this.#copyButton(what, command.command)}</div>`;
  }

  #todayLine(row: RowView, line: TodayLine) {
    const record = line.record;
    if (record === null) return this.#historyLine(line);
    const key = `today:${row.key}\n${record.kind}\n${record.at}\n${record.piece ?? record.spec}`; // noqa: MX7 -- a key
    const shown = this.#recordsShown.has(key);
    return this.#historyLine(line, html`<button type="button" class="act" data-action="show-record"
      aria-expanded=${shown ? "true" : "false"} @click=${() => this.#toggleRecord(key)}>${shown ? HIDE : SHOW}</button>`,
      shown ? recordText(record) : nothing);
  }

  #historyLine(line: HistoryLine, show: TemplateResult | typeof nothing = nothing,
               text: TemplateResult | typeof nothing = nothing) {
    return html`<div class="history-entry" data-line="today">
      <div class="line"><span><span class="tm d">${line.time}</span>${line.what}</span>${show}</div>
      ${line.first !== null ? html`<span class="sub">${line.first}</span>` : nothing}${text}</div>`;
  }

  #auto(row: RowView, auto: AutoView) {
    const key = `${row.key}\n${auto.spec.name}`;
    const timer = auto.timer !== null && installed("services") ? auto.timer : null;
    // With its one line, the state words go under it.
    const below = auto.doc !== null;
    return html`<div data-spec=${auto.spec.name}>
      <div class="line"><span><span>${auto.spec.name}</span>${auto.doc !== null
        ? html`<span class="d" data-line="doc"> · ${auto.doc}</span>` : nothing}${auto.state !== null && !below
        ? html`<span class="d" data-line="state"> ${auto.state}</span>` : nothing}</span>${timer !== null
        ? html`<button type="button" class="act" data-action="services"
          @click=${() => navigate("services", timer)}>${SERVICES}</button>` : nothing}</div>
      ${auto.state !== null && below ? html`<span class="sub" data-line="state">${auto.state}</span>` : nothing}
      ${auto.lines.map((line) => html`<span class="sub" data-line="auto">${line}</span>`)}
      ${this.#command(auto.run.label, auto.run, `run:${key}`)}
      ${this.#command(auto.forget.label, auto.forget, `forget:${key}`)}
    </div>`;
  }

  #rules(rules: RulesView) {
    const shown = this.#rulesShown;
    return html`<div class="r" data-part="rules"><span class="k">${RULES}</span><div class="f">
      <div class="line"><span data-line="rules">${rules.head}</span>${rules.lines.length > 0 ? html`<button type="button"
        class="act" data-action="show-rules" aria-expanded=${shown ? "true" : "false"}
        @click=${() => { this.#rulesShown = !shown; this.requestUpdate(); }}>${shown ? HIDE : SHOW}</button>` : nothing}</div>
      ${shown && rules.lines.length > 0 ? html`<pre data-line="rules-text">${rules.lines.join("\n")}</pre>
        ${rules.after.map((line) => html`<span class="sub">${line}</span>`)}` : nothing}
    </div></div>`;
  }

  #foot(row: RowView, view: OpenedView, drawn: Drawn) {
    const shown = this.#commandsShown;
    return html`<div class="foot" data-part="foot">
        <button type="button" class="a" data-action="add-piece"
          aria-expanded=${this.#openAdd ? "true" : "false"} @click=${() => this.#toggleAddList()}>${ADD_A_PIECE}</button>
        <button type="button" class="a" data-action="refresh"
          @click=${() => this.#startAct("refresh", row.key, [], `foot:${row.key}`, row.name)}>${REFRESH}</button>
        ${view.project !== null ? html`<button type="button" data-action="project"
          @click=${() => navigate("projects", `open/${encodeURIComponent(view.project ?? "")}`)}>Project ${view.project}</button>`
          : nothing}
        <button type="button" data-action="settings" @click=${() => navigate("ui", "settings/repo")}>${SETTINGS_LINK}</button>
        <button type="button" data-action="show-commands" aria-expanded=${shown ? "true" : "false"}
          @click=${() => { this.#commandsShown = !shown; this.requestUpdate(); }}>${COMMANDS} · ${shown ? HIDE : SHOW}</button>
      </div>
      ${shown ? html`<div class="cmds" data-part="commands">${view.commands.map((command) =>
        this.#command(command.label, command, `command:${row.key}\n${command.label}`))}</div>` : nothing}
      ${this.#openAdd ? this.#addList(row, drawn) : nothing}
      ${this.#actAt(`foot:${row.key}`, drawn, true)}`;
  }

  /** Whether `Turn on`'s confirm for this piece is open. */
  #turningOn(row: RowView, line: PieceLine): boolean {
    const acting = this.#acting;
    return acting !== null && acting.act === "enable" && acting.root === row.key && acting.picked[0] === line.piece.id;
  }

  #toggleTurnOff(key: string): void {
    this.#turnOff = this.#turnOff === key ? null : key;
    this.requestUpdate();
  }

  #toggleIn(set: Set<string>, key: string): void {
    if (set.has(key)) set.delete(key);
    else set.add(key);
    this.requestUpdate();
  }

  // -- Add a repo --------------------------------------------------------------------------

  /** `Add a repo`: the folder, what the plan says of it, each offered piece as a switch,
   * then the plan's lines and `Add <n> pieces` or `Add to the list`, and `Cancel`. */
  #adder(drawn: Drawn, acts: boolean) {
    const acting = this.#acting !== null && this.#acting.at === "add" ? this.#acting : null;
    const order = offeredOrder(drawn.value.offered);
    const picked = new Set(this.#addPicked);
    const plan = acting?.plan ?? null;
    const said = acting === null ? null : acting.failed ?? (plan === null ? READING : folderLine(plan));
    const asking = acting === null || acting.outcome === null || acting.outcome === "changed";
    const view = acting === null || plan === null || plan.refusal !== null ? null : confirmView(plan, {
      act: "add-repo", repo: acting.repo, picked: acting.picked, offered: drawn.value.offered, home: drawn.value.home,
    });
    return html`<div class="cf add" data-part="add-repo" role="group" aria-label=${ADD_A_REPO}>
      <p class="q">${ADD_A_REPO}</p>
      <div class="cr"><span class="k">${FOLDER}</span><span class="f"><input class="fld" type="text" data-line="folder"
          aria-label=${FOLDER} spellcheck="false" autocomplete="off" .value=${this.#folder}
          @input=${(event: Event) => this.#typed((event.target as HTMLInputElement).value)}>${said !== null
          ? html`<span class="sub" data-line="folder-said">${said}</span>` : nothing}</span></div>
      ${order.length > 0 ? html`<div class="cr"><span class="k">${PIECES}</span><span class="f">${order.map((piece) =>
        html`<span class="tick" data-piece=${piece.id}><button type="button" class="sw" role="switch"
          aria-checked=${picked.has(piece.id) ? "true" : "false"} aria-label=${piece.name} data-action="switch"
          @click=${() => this.#switchPiece(piece.id, order.map((one) => one.id))}></button>${piece.name}</span>`)}</span></div>`
        : nothing}
      ${acting !== null && acting.outcome === "changed" ? this.#answer(acting) : nothing}
      ${acting !== null && asking && view !== null ? this.#planLines(acting, view) : nothing}
      ${acting !== null && !asking ? this.#answer(acting) : nothing}
      <div class="btns">${asking && view?.go != null && acting !== null ? html`<button type="button" class="btn"
          data-action="go" ?disabled=${!acts || acting.sending} @click=${() => void this.#send(acting)}>${view.go}</button>`
          : nothing}
        <button type="button" class="lnk" data-action="cancel" @click=${() => this.#toggleAdding(null)}>${
          asking && view?.idle == null ? CANCEL : CLOSE}</button></div>
    </div>`;
  }

  // -- confirms and answers ----------------------------------------------------------------

  /** The open act, when it is drawn at `at`. */
  #actAt(at: string, drawn: Drawn, acts: boolean) {
    const acting = this.#acting;
    if (acting === null || acting.at === "add" || this.#placeOf(acting, drawn) !== at) return nothing;
    return this.#confirm(acting, drawn, acts);
  }

  /** The confirm in place: its question, the plan's lines (or why it can't be read), the
   * button and `Cancel`; once answered, the answer under the question and `Close`. After
   * `changed` the answer's line comes first and the new plan's confirm under it. */
  #confirm(acting: Acting, drawn: Drawn, acts: boolean) {
    const value = drawn.value;
    const view = acting.plan === null ? null : confirmView(acting.plan, {
      act: acting.act, repo: acting.repo, picked: acting.picked, offered: value.offered, home: value.home,
    });
    const asking = acting.outcome === null || acting.outcome === "changed";
    const title = acting.act !== "add-repo" ? view?.title ?? null : acting.at === "add" ? null : rowAddTitle(acting.repo);
    return html`<div class="cf" data-part="confirm" data-act=${acting.act} role="group" aria-label=${title ?? acting.act}>
      ${title !== null ? html`<p class="q" data-line="question">${title}</p>` : nothing}
      ${acting.outcome === "changed" ? this.#answer(acting) : nothing}
      ${asking ? this.#planLines(acting, view) : this.#answer(acting)}
      <div class="btns">${asking && view?.go != null ? html`<button type="button" class="btn" data-action="go"
          ?disabled=${!acts || acting.sending} @click=${() => void this.#send(acting)}>${view.go}</button>` : nothing}
        <button type="button" class="lnk" data-action="cancel" @click=${() => this.#cancel(acting)}>${
          asking && view?.idle == null ? CANCEL : CLOSE}</button></div>
    </div>`;
  }

  /** A plan's lines: `Writes`, `Then` with any line to add to another tool's hook, and
   * `Leaves`; or, when the act would change nothing, the line that says so and any line
   * still to add; or the plan's refusal; or `Reading…`, or why the plan can't be read. */
  #planLines(acting: Acting, view: ConfirmView | null) {
    if (acting.failed !== null) return html`<p class="sm" data-line="plan-failed">${acting.failed}</p>`;
    if (view === null) return html`<p class="sm d" data-line="reading">${READING}</p>`;
    if (view.refusal !== null) return html`<p class="sm" data-line="refusal">${view.refusal}</p>`;
    const key = `${acting.at}\n${acting.act}`; // noqa: MX7 -- a key
    const chain = view.chain.map((one, at) => html`<div class="cr" data-line="chain"><span class="k">${
      view.then.length === 0 && at === 0 ? THEN : ""}</span><span class="f">${one.text}<span class="cmd"><code>${
      one.line}</code>${this.#copyButton(`chain:${key}\n${at}`, one.line)}</span></span></div>`);
    if (view.idle !== null) return html`<p class="sm" data-line="idle">${view.idle}</p>${chain}`;
    return html`${view.writes.map((line, at) => labelled(at === 0 ? WRITES : "", line, "writes"))}
      ${view.then.map((line, at) => labelled(at === 0 ? THEN : "", line, "then", false))}
      ${chain}
      ${view.leaves !== null ? labelled(LEAVES, view.leaves, "leaves") : nothing}`;
  }

  /** An act's answer: its first line, the verb's lines, what to copy, and after `partial`
   * the `Refresh` act with the refresh command. */
  #answer(acting: Acting) {
    const view = acting.answer;
    if (view === null) return nothing;
    const key = `${acting.at}\n${acting.act}`; // noqa: MX7 -- a key
    return html`<div class="ans" data-part="answer" data-outcome=${acting.outcome ?? ""}>
      ${view.head !== null ? html`<p class=${view.heavy ? "h" : ""} data-line="answer">${view.head}</p>` : nothing}
      ${view.lines.map((line) => html`<p class=${view.dim ? "d" : ""} data-line="said">${line}</p>`)}
      ${view.copies.map((copy, at) => html`<div data-line="copy">${copy.text === copy.copy
        ? html`<div class="cmd"><span>${copy.text}</span>${this.#copyButton(`answer:${key}\n${at}`, copy.copy)}</div>`
        : html`<p>${copy.text}</p><div class="cmd"><code>${copy.copy}</code>${
          this.#copyButton(`answer:${key}\n${at}`, copy.copy)}</div>`}</div>`)}
      ${view.refresh ? html`<div class="line"><button type="button" class="act on" data-action="refresh"
        @click=${() => this.#startAct("refresh", acting.root, [], acting.at, acting.repo)}>${REFRESH}</button></div>`
        : nothing}
      ${view.command !== null ? this.#command(view.command.label, view.command, `answer:${key}\nrefresh`) : nothing}
    </div>`;
  }

  /** The open repo's `Add a piece`: each offered piece not in it, with its place and doc,
   * and `Add` or `Picked`. */
  #addList(row: RowView, drawn: Drawn) {
    const repo = row.repo;
    if (repo === null) return nothing;
    const rows = addRows(repo, drawn.value.offered, new Set(this.#picked));
    const order = rows.map((one) => one.piece.id);
    return html`<div class="cf" data-part="add-piece">
      <p class="q" data-line="question">${ADD_A_PIECE} to ${row.name}</p>
      ${rows.length === 0 ? html`<p class="sm d" data-line="none">${NONE_TO_ADD}</p>` : rows.map((one) => html`<div
        class="cr" data-piece=${one.piece.id}><span class="k">${one.name}</span><span class="f d">${one.where} · ${
        one.doc}</span><button type="button" class="x act ${one.picked ? "on" : ""}" data-action="pick"
        aria-pressed=${one.picked ? "true" : "false"} @click=${() => this.#pick(row, one.piece.id, order)}>${
        one.button}</button></div>`)}
    </div>`;
  }

  // -- Pieces ------------------------------------------------------------------------------

  #pieces(drawn: Drawn, _acts: boolean) {
    const view = drawn.pieces;
    const shown = this.#piecesShown;
    return html`<section class="moxi-section" data-group="pieces" aria-labelledby="pieces-head">
      <div class="moxi-section-head"><h2 id="pieces-head"><moxi-ui-icon name="hook"></moxi-ui-icon>${PIECES}</h2></div>
      <div class="moxi-box pieces">
        <div class="line"><span><span data-line="count">${view.count}</span>${view.names !== ""
          ? html`<span class="d" data-line="names"> · ${view.names}</span>` : nothing}</span>${view.rows.length > 0
          ? html`<button type="button" class="act on" data-action="show-pieces" aria-expanded=${shown ? "true" : "false"}
            @click=${() => this.#togglePieces()}>${shown ? HIDE : SHOW}</button>` : nothing}</div>
        ${shown ? html`${repeat(view.rows, (row) => row.piece.id, (row) => html`<div class="pc" data-piece=${row.piece.id}>
            <div class="line"><span>${row.name} <span class="d">${row.from}</span></span><span class="r d sm"
              data-line="where">${row.where}</span></div>
            <p class="sm"><span>${row.event}</span><span class="d git">${row.git}</span><span class="d"> · ${row.doc}</span></p>
          </div>`)}
          ${view.sentence !== null ? html`<p class="said sm" data-line="sentence">${view.sentence}</p>` : nothing}` : nothing}
        ${view.refused.map((line) => html`<p class="said sm" data-line="refused">${line}</p>`)}
      </div>
    </section>`;
  }
}

/** One failure notice, `line` its summary, as a status a screen reader reads out. */
function failure(line: string, part: string) {
  return html`<div class="failure" role="status" data-line=${part}><moxi-ui-notice kind="failure"
    summary=${line}></moxi-ui-notice></div>`;
}

/** A summary's words, each number in the text's colour and the rest dim. */
function counts(text: string) {
  return text.split(/(\d+)/).map((part, at) => (at % 2 === 1 ? html`<b>${part}</b>` : part));
}

/** One key per item: its repo, what it was made from and its title. */
function itemKey(item: Item): string {
  return `${item.repo.root}\n${item.source}\n${item.title}`;
}

/** A confirm's row: its label at the left, then the line, its first phrase in the text's
 * colour and the rest (from the first ` · `) dim. */
function labelled(label: string, line: string, part: string, split = true) {
  const cut = split ? line.indexOf(" · ") : -1;
  return html`<div class="cr" data-line=${part}><span class="k">${label}</span><span class="f">${cut < 0 ? line
    : html`${line.slice(0, cut)}<span class="d">${line.slice(cut)}</span>`}</span></div>`;
}

/** A record's whole text, as `Show` opens it. */
function recordText(record: RecordRow) {
  return html`<pre data-line="record">${record.text}</pre>`;
}

if (!customElements.get(TAG)) customElements.define(TAG, RepoPage);
