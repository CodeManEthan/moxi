// <moxi-ui-home>: Home, the shell's first page. One main spot, then a row per row
// component that has something to report.
//
// The spot holds the main piece the installed modules announce (`home_as: "main"`), the
// one with the lowest `order`. With none, or with one that did not load, it says
// `Nothing needs you.`, unless a row needs the user, when it stays empty; while a piece
// is loading it says nothing. The phone gets no spot at all: its Home is the rows, under
// the shell's line that says the phone only reads, and Home adds what stays at the desk
// (`homeSentence`): `Launch and answer at the desk.`, or `Launch at the desk.` while the
// phone's acts are mounted; with no launcher installed, nothing.
//
// A main piece that shows a side panel at the window's right edge says how wide it is with
// a `moxi-home-side` event, and Home moves its column to the centre of what the panel
// leaves, in a window wide enough for both. When the shell is drawing its own side panels
// (`data-panels` on `#moxi-shell`, and `moxi-page-frame` when that changes) Home leaves
// the column centred in the page area: the shell reserves only the part of the options
// panel that reaches past the right side, and only while 700 px of the page area remain.
// With no side panel drawn, the 1100 px rule stands. The desk layout's wider column also
// narrows to the room beside the panel, so there both rules are one: it moves while 600 px
// remain. Home moves the column with a margin and a width only: a transform, a filter or
// `contain` here would make Home, not the window, the box a piece's `position: fixed`
// panel is placed in.
//
// A row component (`home_as: "row"`) is placed in a host that stays hidden, as soon as the
// modules list names it. It reports its line with a `moxi-home-row` event and Home draws
// the row, so every row looks the same: the component's title, the parts of the fact, the
// time. Home listens for as long as it is open, so a row shows from its first report
// however late that comes, and goes when the component reports null. A row that opens
// shows its component's host under it. A row held open `bare` has no line: its host takes
// the row's full width and the component draws its own heading. A component whose script
// does not load shows nothing here.
//
// A facts component (`home_as: "facts"`) draws nothing: it reports facts about things
// another module's row draws, by key, with a `moxi-home-facts` event. Home places each
// once, in a host that stays hidden, merges their reports by key, and sets the result as
// the `facts` property of every row component whose `about` is the same kind, again
// whenever a report changes it. For harnesses it adds the figures of every row report
// that names the harness. A row component never reads another module: what it shows of
// one comes only as this data.
//
// On the desk, while a component of the `tools` section is installed, Home is the desk
// layout instead: the title and the count line (`home-count.ts`), the main spot, then each
// section (`home_as` `agents`, `projects`, `tools`, `log`) with its components by `order`,
// each drawing itself at the column's full width. Rows draw no line there: they stay
// placed and hidden, and reach the page only through the count line. Sections report and
// take facts as rows do. The phone, and a desk without a `tools` component, keep the rows;
// on the phone a `log` component is a row too, in its place by `order`.
//
// While the desk first fills in, a section is shown once the main spot is placed and every
// section above it has reported or failed, so the sections appear from the top down and none
// pushes a shown one away. After `FILL_MS` all are shown, whatever is still out. A section
// not shown yet keeps its room, so what it measures is right. Something may still move a
// control between press and release (a tool box that takes a plan meter, an answer later than
// the limit): the press counts all the same (`press.ts`).
// After the first fill, new section components take no room until they report, fail, or
// reach the limit. Components already on the desk stay shown while the new ones wait.
//
// Each draw, in either layout, hands every row's and section's last report to the shell's
// needs list (`SENDERS_EVENT`), which the right side panel reads too, and the count line
// draws the count the list gives back.

import { css, html, LitElement, nothing, unsafeCSS } from "lit";
import type { PropertyValues } from "lit";
import { repeat } from "lit/directives/repeat.js";
import { components, gateway, gatewayActs, installed, navigate, phoneLine, place, subscribe } from "/m/ui/client.js";

import "./home-count.ts";
import { countOf, failingAt, SENDERS_EVENT } from "./home-count-model.ts";
import type { Count, Handed } from "./home-count-model.ts";
import { anyNeeds, CLEAR_PX, DESK_CLEAR_PX, DESK_COLUMN_PX, deskBeside, handedFacts, homeSentence, inOrder, readFacts, readReport, readSide,
         rowMode, rowOpen, shownRows, SIDE_FROM_PX, sideMargin } from "./home-model.ts";
import type { About, HandedFact, KeyedFact, RowReport } from "./home-model.ts";
import { placeOnceMore, scriptFailure } from "./place-model.ts";
import { keepPresses } from "./press.ts";
import { homeFacts, homeRows, homeSections, mainPiece, refusedSeats, SECTIONS } from "./views.ts";
import type { HomeSeat, ModuleView, Section } from "./views.ts";

const TAG = "moxi-ui-home";
/** The event a row component reports its line with. */
const REPORT = "moxi-home-row";
/** The event a facts component reports its facts with. */
const FACTS = "moxi-home-facts";
/** The kinds of key facts are joined by. */
const ABOUTS: readonly About[] = ["session", "harness"];
/** The event the main piece says its side panel's width with. */
const SIDE = "moxi-home-side";
/** Holds the column's left margin while a side panel is shown. */
const SIDE_MARGIN = "--moxi-home-side-margin";
/** Holds the desk column's width while a side panel stands beside it. */
const SIDE_COLUMN = "--moxi-home-side-column";

/** The wait from the first section placed, or from a section's arrival on a filled desk. */
const FILL_MS = 1000;

/** One row component on Home. */
interface Row extends HomeSeat {
  key: string;
  /** Where its script is, so a module that changes its script is placed again. */
  url: string;
  /** Holds the component; shown only while the row is open. */
  host: HTMLElement;
  report: RowReport | null;
  /** Opened by a click. */
  clicked: boolean;
  /** Its script did not load. */
  failed: boolean;
  /** It has reported since Home placed it. */
  heard: boolean;
}

/** One facts component on Home. */
interface FactsSeat extends HomeSeat {
  key: string;
  url: string;
  /** Holds the component; never shown. */
  host: HTMLElement;
  facts: KeyedFact[] | null;
}

/** A row component that takes facts, as Home hands them. */
type Taker = Element & { facts?: Record<string, HandedFact> };

function scriptOf(seat: { module: string; name: string }): string {
  return components(seat.module).find((comp) => comp.name === seat.name)?.url ?? "";
}

/** Places `piece`'s component in `host`, with one more try for a script whose fetch was
 * dropped; false when it could not be placed or `current` no longer holds. */
async function seat(host: Element, piece: { module: string; name: string }, current: () => boolean): Promise<boolean> {
  const url = scriptOf(piece);
  const load = await placeOnceMore(() => place(host, piece.module, piece.name),
                                   async () => (url === "" ? "no script" : await scriptFailure(piece.module, url)),
                                   current);
  return load !== null && "placed" in load;
}

/** Whether `start` is inside a shell that is drawing side panels. `closest` stays in
 * one tree, and Home is in the page element's shadow root. */
function shellHasPanels(start: Node): boolean {
  let node: Node | null = start;
  while (node !== null) {
    if (node instanceof Element && node.id === "moxi-shell") return node.hasAttribute("data-panels");
    const root = node.getRootNode();
    node = root instanceof ShadowRoot ? root.host : node.parentElement;
  }
  return false;
}

/** The element that holds the focus under `root`, followed through each shadow root. */
function deepFocus(root: DocumentOrShadowRoot): Element | null {
  let at = root.activeElement;
  while (at?.shadowRoot?.activeElement) at = at.shadowRoot.activeElement;
  return at;
}

export class UiHome extends LitElement {
  static styles = css`
    :host { display: block; max-width: 680px; margin: 0 auto; padding-top: 138px; min-width: 0; }
    * { box-sizing: border-box; }
    .spot { min-height: 150px; }
    .quiet { margin: 0; font-size: 22px; line-height: 150px; text-align: center; letter-spacing: -0.005em; }
    .rows { display: flex; flex-direction: column; margin-top: 40px; border-top: 1px solid var(--moxi-border); }
    .row { display: grid; grid-template-columns: 96px 1fr auto; align-items: baseline; width: 100%;
           padding: 12px 2px; border: 0; border-bottom: 1px solid var(--moxi-border); background: none;
           color: var(--moxi-text); font: inherit; font-size: 14px; text-align: left; text-decoration: none; }
    a.row, button.row { cursor: pointer; }
    .label, .time { color: var(--moxi-text-dim); }
    .time { font-variant-numeric: tabular-nums; }
    .fact { min-width: 0; padding-right: 18px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .heavy { font-weight: 600; }
    .entry.open .row { border-bottom: 0; padding-bottom: 5px; }
    .seat { padding: 0 2px 7px 98px; border-bottom: 1px solid var(--moxi-border); }
    .seat.bare { padding: 0; border-bottom: 0; }
    :focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: -2px; }
    :host([desk]) { max-width: var(${unsafeCSS(SIDE_COLUMN)}, ${unsafeCSS(DESK_COLUMN_PX)}px); padding: 32px 0 48px;
                    margin-left: var(${unsafeCSS(SIDE_MARGIN)}, auto); }
    .part { display: block; margin-top: 28px; }
    .section.waiting { visibility: hidden; }
    .spot.desk { min-height: 0; }
    :host([desk]) .seat { padding: 0 0 10px; margin-bottom: 18px; }
    [hidden] { display: none; }
    @media (min-width: ${unsafeCSS(SIDE_FROM_PX)}px) {
      :host { margin-left: var(${unsafeCSS(SIDE_MARGIN)}, auto); }
    }
    :host-context(#moxi-shell[data-panels]) { margin-left: auto; margin-right: auto; }
    @media (max-width: 720px) {
      :host { padding-top: 0; }
      .spot { margin-top: 10px; }
      .rows { margin-top: 10px; }
      .rows.phone { margin-top: 0; }
      .row { grid-template-columns: 1fr auto; row-gap: 2px; }
      .fact { grid-row: 2; grid-column: 1 / 3; padding-right: 0; white-space: normal; overflow-wrap: anywhere; }
      .fact:empty { display: none; }
      .time { grid-row: 1; grid-column: 2; }
      .seat { padding-left: 2px; }
    }
  `;

  static properties = {
    modules: { state: true },
    rows: { state: true },
    main: { state: true },
    loading: { state: true },
  };

  modules: ModuleView[] | null = null;
  rows: Row[] = [];
  /** The facts components, in the order `homeFacts` gives. */
  sources: FactsSeat[] = [];
  /** The facts last handed to the rows, by kind, with their JSON to tell a change. */
  #handed = new Map<About, { json: string; facts: Record<string, HandedFact> }>();
  /** The facts of several kinds merged into one, by the kinds' list, until one changes. */
  #merged = new Map<string, Record<string, HandedFact>>();
  /** The refused rows and sections of installed modules. */
  #refused: ReturnType<typeof refusedSeats> = [];
  /** The width of the main piece's side panel; 0 for none. */
  #sideWidth = 0;
  #factsHost = document.createElement("div");
  /** The main piece shown: its module and name, or null while there is none. */
  main: string | null = null;
  /** True while a main piece is announced and has neither been placed nor failed. */
  loading = false;
  #spot = document.createElement("div");
  #wanted = "";
  #placing = 0;
  #stop: (() => void) | null = null;
  /** The piece in the spot whose side panel the column stands beside. */
  #sider: Node | null = null;
  #onFrame = (): void => { this.#margin(); };
  /** The first desk has reported or reached its limit. */
  #filled = false;
  #fillTimer: ReturnType<typeof setTimeout> | undefined;
  /** The deadline for new components of each section on a filled desk. */
  #arrivalTimers = new Map<Section, ReturnType<typeof setTimeout>>();
  /** The element inside the rows that held the focus when this update began. */
  #focused: HTMLElement | null = null;

  constructor() {
    super();
    this.#factsHost.className = "facts";
    this.#factsHost.hidden = true;
    this.#spot.addEventListener(SIDE, (event) => {
      event.stopPropagation();
      this.#side(event.target as Node, readSide((event as CustomEvent).detail));
    });
    // A piece that leaves the spot takes its panel with it.
    new MutationObserver(() => {
      if (this.#sider !== null && !this.#spot.contains(this.#sider)) this.#side(null, 0);
    }).observe(this.#spot, { childList: true, subtree: true });
    if (!gateway()) keepPresses(this);
  }

  connectedCallback(): void {
    super.connectedCallback();
    this.#sayDesk();
    addEventListener("moxi-page-frame", this.#onFrame);
    this.#stop = subscribe("ui", "modules", (data) => {
      this.modules = Array.isArray(data?.modules) ? data.modules : [];
    });
  }

  disconnectedCallback(): void {
    super.disconnectedCallback();
    removeEventListener("moxi-page-frame", this.#onFrame);
    this.#stop?.();
    this.#stop = null;
  }

  protected willUpdate(changed: PropertyValues): void {
    this.#focused = this.#focusInRows();
    if (!changed.has("modules") || this.modules === null) return;
    this.#sayDesk();
    // The phone has no sections: the log's components are rows there.
    const sections = homeSections(this.modules);
    const seated: HomeSeat[] = !gateway() ? sections
      : sections.filter((item) => item.as === "log").map((item) => ({ ...item, as: "row" }));
    this.#seatRows([...homeRows(this.modules), ...seated].filter((row) => installed(row.module)));
    this.#refused = refusedSeats(this.modules.filter((mod) => installed(mod.name)));
    this.#seatFacts(homeFacts(this.modules).filter((item) => installed(item.module)));
    this.#handFacts();
    if (!gateway()) void this.#seatMain(mainPiece(this.modules.filter((mod) => installed(mod.name))));
  }

  /** On the phone, tells the shell's reads-only line what stays at the desk. */
  #sayDesk(): void {
    if (gateway()) phoneLine(this, homeSentence(gatewayActs(), installed("launcher")));
  }

  /** Whether Home is the desk layout: on the desk, with a `tools` component installed. */
  #isDesk(): boolean {
    return !gateway() && this.rows.some((row) => row.as === "tools");
  }

  /** A row that moves takes its element out of the document and back, which drops the
   * focus from anything inside it; the element that held it gets it back. */
  protected updated(): void {
    const kept = this.#focused;
    this.#focused = null;
    if (kept !== null && kept.isConnected && deepFocus(document) !== kept) kept.focus();
  }

  /** The element that holds the focus, followed through each shadow root, when it is
   * inside the rows. */
  #focusInRows(): HTMLElement | null {
    const root = this.renderRoot as ShadowRoot;
    const mine = root.activeElement;
    if (mine === null || !root.querySelector(".rows")?.contains(mine)) return null;
    const deepest = deepFocus(root);
    return deepest instanceof HTMLElement ? deepest : null;
  }

  /** Keeps a row for every row component the modules list names, each placed once. */
  #seatRows(seats: HomeSeat[]): void {
    const kept = new Map(this.rows.map((row) => [row.key, row]));
    this.rows = seats.map((item) => {
      const key = `${item.module}.${item.name}`;
      const url = scriptOf(item);
      const old = kept.get(key);
      if (old !== undefined && old.url === url && old.as === item.as) return Object.assign(old, item);
      const host = document.createElement("div");
      host.className = item.as === "row" ? "seat" : "part";
      const word = SECTIONS.find((section) => section === item.as);
      host.hidden = item.as === "row" || (this.#filled && word !== undefined);
      if (word !== undefined && this.#filled && !this.#arrivalTimers.has(word)) {
        this.#arrivalTimers.set(word, setTimeout(() => this.#revealArrivals(word), FILL_MS));
      }
      const row: Row = { ...item, key, url, host, report: null, clicked: false, failed: false, heard: false };
      host.addEventListener(REPORT, (event) => {
        event.stopPropagation();
        this.#heard(row, (event as CustomEvent).detail);
      });
      void seat(host, item, () => this.rows.includes(row)).then((placed) => {
        if (!this.rows.includes(row)) return;
        if (placed) {
          this.#handTo(row);
          if (row.as !== "row" && this.#isDesk()) this.#limitFill();
        } else {
          row.failed = true;
          this.requestUpdate();
        }
      });
      return row;
    });
  }

  /** Keeps every facts component the modules list names, each placed once in the hidden
   * host. One that is no longer named takes its facts with it. */
  #seatFacts(seats: HomeSeat[]): void {
    const kept = new Map(this.sources.map((item) => [item.key, item]));
    this.sources = seats.flatMap((item) => {
      if (item.about.length === 0) return [];
      const key = `${item.module}.${item.name}`;
      const url = scriptOf(item);
      const old = kept.get(key);
      if (old !== undefined && old.url === url) {
        kept.delete(key);
        return [Object.assign(old, item)];
      }
      const host = document.createElement("div");
      const source: FactsSeat = { ...item, key, url, host, facts: null };
      host.addEventListener(FACTS, (event) => {
        event.stopPropagation();
        source.facts = readFacts((event as CustomEvent).detail);
        this.#handFacts();
      });
      void seat(host, item, () => this.sources.includes(source));
      return [source];
    });
    for (const gone of kept.values()) gone.host.remove();
    this.#factsHost.replaceChildren(...this.sources.map((item) => item.host));
  }

  /** Works out the facts for each kind of key and hands them to every row that takes
   * that kind, when they changed. */
  #handFacts(): void {
    const reports = this.rows.map((row) => row.report);
    for (const about of ABOUTS) {
      const facts = handedFacts(this.sources, about, reports);
      const json = JSON.stringify(facts);
      if (this.#handed.get(about)?.json !== json) {
        this.#handed.set(about, { json, facts });
        this.#merged.clear();
      }
    }
    for (const row of this.rows) this.#handTo(row);
  }

  /** Sets the facts of its kinds, as one map, on a row or section component that takes
   * facts, unless it has them. Keys of two kinds never meet: a claim is no harness name. */
  #handTo(row: Row): void {
    const taker = row.host.firstElementChild as Taker | null;
    if (row.about.length === 0 || taker === null) return;
    const kinds = row.about.join(" ");
    let facts = this.#merged.get(kinds);
    if (facts === undefined) {
      const maps = row.about.map((about) => this.#handed.get(about)?.facts ?? {});
      facts = maps.length === 1 && maps[0] !== undefined ? maps[0]
        : maps.reduce((all, one) => Object.assign(all, one), Object.create(null) as Record<string, HandedFact>);
      this.#merged.set(kinds, facts);
    }
    if (taker.facts !== facts) taker.facts = facts;
  }

  #heard(row: Row, detail: unknown): void {
    row.report = readReport(detail);
    row.heard = true;
    this.#handFacts();
    // A component that holds itself open, or no longer opens, is closed once it lets go.
    // On the desk one whose failing words are gone is closed too: it never opens unasked.
    if (row.report === null || !row.report.opens || row.report.open
        || (this.#isDesk() && !failingAt(row.report.needs))) row.clicked = false;
    if (row.as === "row") this.#show(row);
    this.requestUpdate();
  }

  /** Shows or hides a row's component, at the row's full width when it is bare, and tells
   * it so with the attribute `open`. */
  #show(row: Row): void {
    const open = rowOpen(row.report, row.clicked);
    row.host.hidden = !open;
    row.host.classList.toggle("bare", row.report?.bare === true);
    row.host.firstElementChild?.toggleAttribute("open", open);
  }

  #toggle(row: Row): void {
    row.clicked = !row.clicked;
    this.#show(row);
    this.requestUpdate();
  }

  /** Moves the column beside a side panel `width` px wide, or back with 0. The page's
   * policy allows no style attribute, so the margin and the width are set on the style
   * object. While the shell's own side panels are drawn, Home steps out of the way and tells
   * the shell the panel's width and how much of the page area must stay clear of it, and the
   * shell keeps the reserve. The desk's column is worked out again at each
   * `moxi-page-frame`, which the shell sends whenever the window's size changes. */
  #side(from: Node | null, width: number): void {
    this.#sider = width > 0 ? from : null;
    this.#sideWidth = width;
    this.#margin();
  }

  #margin(): void {
    const desk = this.#isDesk();
    // Home sits in the page element's shadow root, so closest() never sees the shell.
    if (shellHasPanels(this)) {
      this.#place("", "");
      this.dispatchEvent(new CustomEvent("moxi-panels-options", {
        detail: { width: this.#sideWidth, clear: desk ? DESK_CLEAR_PX : CLEAR_PX }, bubbles: true, composed: true,
      }));
      return;
    }
    if (desk) {
      const beside = deskBeside(document.documentElement.clientWidth, this.#sideWidth);
      this.#place(beside?.margin ?? "", beside === null ? "" : `${beside.width}px`);
    } else this.#place(sideMargin(this.#sideWidth), "");
  }

  /** Sets the column's left margin and the desk column's width; "" leaves each as it is
   * with no panel. */
  #place(margin: string, column: string): void {
    this.style.setProperty(SIDE_MARGIN, margin);
    this.style.setProperty(SIDE_COLUMN, column);
  }

  async #seatMain(piece: HomeSeat | null): Promise<void> {
    const wanted = piece === null ? "" : `${piece.module}.${piece.name} ${scriptOf(piece)}`;
    if (wanted === this.#wanted) return;
    this.#wanted = wanted;
    const mine = (this.#placing += 1);
    this.#spot.replaceChildren();
    this.main = null;
    this.loading = piece !== null;
    if (piece === null) return;
    const placed = await seat(this.#spot, piece, () => mine === this.#placing);
    if (mine !== this.#placing) return;
    this.loading = false;
    if (placed) this.main = wanted;
  }

  render() {
    if (this.modules === null) return nothing;
    const desk = this.#isDesk();
    this.toggleAttribute("desk", desk);
    this.#margin();
    const count = this.#count();
    const opened = desk
      ? this.rows.find((row) => row.clicked && count.failing.some((fail) => fail.key === row.key && fail.opens))
      : undefined;
    const phone = gateway();
    // The spot keeps its place while the count and sections come and go around it.
    return html`
      ${desk ? this.#countLine(count, opened) : nothing}
      ${phone ? nothing : html`<section class=${desk ? "spot desk" : "spot"}>${this.#spot}${
        !desk && this.main === null && !this.loading && !anyNeeds(this.rows)
        ? html`<p class="quiet">Nothing needs you.</p>` : nothing}</section>`}
      ${desk ? this.#deskSections(opened) : this.#plainRows(phone)}
      ${this.#factsHost}`;
  }

  #plainRows(phone: boolean) {
    const rows = this.rows.filter((row) => row.as === "row");
    return html`<nav class=${phone ? "rows phone" : "rows"} aria-label="Now" ?hidden=${shownRows(rows).length === 0}>
        ${repeat(inOrder(rows), (row) => row.key, (row) => html`<div
          class=${rowOpen(row.report, row.clicked) ? "entry open" : "entry"} data-row=${row.key}
          ?hidden=${row.report === null}>
          ${row.report === null || row.report.bare ? nothing : this.#line(row, row.report)}${row.host}</div>`)}
      </nav><div class="held" hidden>${this.rows.filter((row) => row.as !== "row").map((row) => row.host)}</div>`;
  }

  /** What the count line reads: every row and section, and every refused one. */
  #senders(): Handed[] {
    const page = (module: string): string | null => (components(module).some((comp) => comp.name === "page")
      ? `/m/${module}/${module === "ui" ? "modules" : ""}` : null);
    return [
      ...this.rows.map((row) => ({ key: row.key, title: row.title, order: row.order, page: page(row.module),
                                   tools: row.as === "tools", section: row.as !== "row", failed: row.failed,
                                   report: row.report, heard: row.heard || row.failed })),
      ...this.#refused.map((item) => ({ key: item.key, title: item.title, order: Infinity, page: null, tools: false, section: false,
                                        failed: true, report: null, heard: true })),
    ];
  }

  /** Hands the senders to the shell's needs list, which the right panel reads too, and
   * takes back the count it works out; without a shell, works it out here. */
  #count(): Count {
    const senders = this.#senders();
    const detail: { senders: Handed[]; count: Count | null } = { senders, count: null };
    dispatchEvent(new CustomEvent(SENDERS_EVENT, { detail }));
    return detail.count ?? countOf(senders);
  }

  /** Lets the wait end `FILL_MS` after the first section is placed. A module's page server
   * starts on its first request, so by then a cold start is over and an answer is near. */
  #limitFill(): void {
    if (this.#filled) return;
    this.#fillTimer ??= setTimeout(() => {
      this.#fillTimer = undefined;
      if (!this.#isDesk()) return;
      this.#filled = true;
      this.requestUpdate();
    }, FILL_MS);
  }

  /** Gives all the arriving components of `word` their space in one step. */
  #revealArrivals(word: Section): void {
    clearTimeout(this.#arrivalTimers.get(word));
    this.#arrivalTimers.delete(word);
    for (const row of this.rows) {
      if (row.as === word) row.host.hidden = false;
    }
  }

  /** The sections that wait for what is above them while the desk first fills in. */
  #waiting(): Set<Section> {
    const waiting = new Set<Section>();
    if (this.#filled) return waiting;
    let out = this.loading;
    for (const word of SECTIONS) {
      const own = this.rows.filter((row) => row.as === word);
      if (out && own.length > 0) waiting.add(word);
      out ||= own.some((row) => !row.heard && !row.failed);
    }
    if (!out) {
      this.#filled = true;
      clearTimeout(this.#fillTimer);
      this.#fillTimer = undefined;
    }
    return waiting;
  }

  #countLine(count: Count, opened: Row | undefined) {
    const failing = (event: Event): void => {
      const row = this.rows.find((one) => one.key === (event as CustomEvent).detail?.key);
      if (row !== undefined) this.#toggle(row);
    };
    return html`<moxi-ui-home-count .count=${count} .showing=${opened?.key ?? null} @moxi-home-failing=${failing}>${
        opened?.host ?? nothing}</moxi-ui-home-count>`;
  }

  #deskSections(opened: Row | undefined) {
    const waiting = this.#waiting();
    return html`${SECTIONS.map((word) => {
        const own = this.rows.filter((row) => row.as === word);
        if (this.#arrivalTimers.has(word) && own.every((row) => !row.host.hidden || row.heard || row.failed)) {
          this.#revealArrivals(word);
        }
        return own.length === 0 ? nothing : html`<section class=${waiting.has(word) ? "section waiting" : "section"}
          data-section=${word}>${repeat(own, (row) => row.key, (row) => row.host)}</section>`;
      })}
      <div class="held" hidden>${this.rows.filter((row) => row.as === "row" && row !== opened).map((row) => row.host)}</div>`;
  }

  #line(row: Row, report: RowReport) {
    const mode = rowMode(report);
    const open = rowOpen(report, row.clicked);
    const cells = html`<span class="label">${row.title}</span><span class="fact">${report.parts.map((part) =>
      (part.heavy ? html`<span class="heavy">${part.text}</span>` : part.text))}</span><span class="time">${
      mode === "toggle" && open ? "Hide" : report.time}</span>`;
    if (mode === "toggle") {
      return html`<button type="button" class="row" aria-expanded=${open ? "true" : "false"}
        @click=${() => this.#toggle(row)}>${cells}</button>`;
    }
    // The shell's own rows lead to the Modules page: its page at "" is this one.
    const route = row.module === "ui" ? "modules" : "";
    if (mode === "held" || !components(row.module).some((comp) => comp.name === "page")) {
      return html`<div class="row">${cells}</div>`;
    }
    return html`<a class="row" href=${`/m/${row.module}/${route}`} @click=${(event: MouseEvent) => {
      if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      navigate(row.module, route);
    }}>${cells}</a>`;
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, UiHome);
