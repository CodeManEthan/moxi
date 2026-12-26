// <moxi-ui-modules>: the Modules page, which <moxi-ui-page> places for the route `modules`
// and every route under it, drawn with `kitStyles`: the page's header (its name; how many
// modules are installed and how many checks fail and warn; at the right when the kept run
// was made and `Check again`), then three sections, each a heading with its icon. Health:
// the kept run's line in a box with its plain mark, then each failing check as a failure
// notice and each warning as a waiting notice, worst first, each opening with its sentence
// (its detail when it has none), with its fix: the words, then the command to copy, which
// `Copy` takes alone. Installed: one box holding one table, a `<moxi-ui-row layout="table">`
// per installed module (Module, What it is, its short line or else its summary, State with
// its plain mark, Version, and the chevron that opens it), the core first among equals, by
// verdict then name. Could add: the modules and extras a person could install, each module
// with what else its install brings, at the desk only.
//
// An opened row shows, each only when its fact is there: Checks (with `Check <name>`, one
// module's doctor run shown in that row alone), Not in use, ui's Servers, Requires, Used
// by, the foot's links, and last Components, whose `Show` places the module's blocks. A
// `Show`'s blocks are placed out of sight in an area held at least a screen tall, and shown
// together once every one has ended its placing and the page root's reads mark is zero, or
// 3 s after the press; so nothing already drawn that a person could press moves under a
// late block.
//
// It writes its own address (`modules/<name>`, `/checks`, `/components`, `ui/servers`,
// `modules/add`) with `setAddress`, and reads the address it was placed with once the first
// `ui.modules` is in. Its words come from `modules-model.ts`; every time goes through
// `times`. On the phone it shows no command, no act, no foot and no Could add, and an opened
// row's checks are one line of counts.
//
// Reads: `ui.modules`, `ui.checks` and `GET /api/checks` (on open and each time the tab
// shows again), `GET /api/catalogue` (desk only, on open and each time `ui.modules`' `at`
// changes), and `ui.servers` only while ui's row is open.

import { css, html, LitElement, nothing } from "lit";
import { repeat } from "lit/directives/repeat.js";
import { api, gateway, kitStyles, navigate, setAddress, subscribe, times, WaitClock } from "/m/ui/client.js";

import { placeBlocks } from "./blocks.ts";
import type { Block } from "./blocks.ts";
import { dimDetail, firstLine, fixView } from "./health-model.ts";
import type { Checks } from "./health-model.ts";
import {
  BlockHold, catalogueFailure, checksView, componentsView, couldAdd, doctorFailure, footItems, healthMark, healthView,
  installedRows, missingLine, modulesSummary, moduleWords, openedBy, phoneCounts, pressFailure, problemKind,
  requiresLine, routeOf, serversView, usedByLine, verdictMark,
} from "./modules-model.ts";
import type {
  CatalogueValue, CheckLine, FootItem, InstalledRow, ModulesValue, OwnCheck, Problem, Shown,
} from "./modules-model.ts";

const TAG = "moxi-ui-modules";
/** How long the page waits before it says `Reading…`. */
const READING_AFTER_MS = 400;
/** How long `Copied` stands in for `Copy`. */
const COPIED_MS = 2_000;
/** The page root's reads mark, as client.js sets it. */
const READING_MARK = "data-reading";

function isChecks(data: unknown): data is Checks {
  return typeof data === "object" && data !== null && Array.isArray((data as Checks).rows);
}

function isModules(data: unknown): data is ModulesValue {
  return typeof data === "object" && data !== null && Array.isArray((data as ModulesValue).modules);
}

function isCatalogue(data: unknown): data is CatalogueValue {
  return typeof data === "object" && data !== null && Array.isArray((data as CatalogueValue).modules);
}

/** The element client.js marks while reads are out. */
function markedRoot(): Element {
  return document.getElementById("moxi-panel") ?? document.documentElement;
}

function readsOut(): number {
  return Number(markedRoot().getAttribute(READING_MARK) ?? "0") || 0;
}

/** A left click with no key held: one the page takes for itself. */
function plainClick(event: MouseEvent): boolean {
  return event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey;
}

/** The card a `Show` places a block in: its title, dim, then the block. */
function blockCard(block: Block, host: HTMLElement): HTMLElement {
  const card = document.createElement("section");
  card.className = "block";
  card.dataset.block = `${block.module}.${block.name}`;
  const title = document.createElement("p");
  title.className = "bt";
  title.textContent = block.title;
  card.append(title, host);
  return card;
}

/** The blocks a `Show` is placing: the module, the hold on them, and whether they still
 * stand. */
interface Showing {
  module: string;
  hold: BlockHold;
  waited: WaitClock;
  current: boolean;
  placed: boolean;
}

const STYLES = css`
  :host { display: block; min-width: 0; color: var(--moxi-text); }
  * { box-sizing: border-box; }
  /* The shell's panel already gives the page its sides and its top. */
  .moxi-page { padding: 0; }
  p { margin: 0; overflow-wrap: anywhere; }
  code { font: 12px/18px var(--moxi-font-mono); color: var(--moxi-text); overflow-wrap: anywhere; }
  a { color: var(--moxi-text); text-decoration: none; }
  a:hover { text-decoration: underline; }
  button.text { padding: 0; margin: 0; border: 0; background: none; color: var(--moxi-text); font: inherit;
                cursor: pointer; }
  button.text:hover:not(:disabled) { text-decoration: underline; }
  .moxi-button moxi-ui-icon[name="chevron"] { transition: none; }
  .moxi-button[aria-expanded="true"] moxi-ui-icon[name="chevron"] { transform: rotate(180deg); }
  :focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: 2px; }
  .d { color: var(--moxi-text-dim); }
  .heavy { font-weight: 600; }
  .sep { margin: 0 8px; color: var(--moxi-text-dim); }
  p.state { padding: 7px 0; color: var(--moxi-text-dim); }
  .moxi-header-acts { color: var(--moxi-text-dim); font-size: var(--moxi-font-size-sm); }
  .moxi-header-acts .sep { margin: 0 2px; }
  /* A line in a box: Health's counts, Could add's offer. */
  .line { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 8px; min-height: var(--moxi-row-height);
          padding: 8px 16px; line-height: 20px; }
  .line > span { min-width: 0; overflow-wrap: anywhere; }
  .line .moxi-button { margin-left: auto; }
  /* A failing check is a failure notice, a warning a waiting notice: one neutral box, the
     problem icon in the failed state's colour or the amber diamond, the detail at 600. */
  .notices { display: grid; gap: 8px; margin-top: 8px; }
  .notice { display: grid; grid-template-columns: auto minmax(0, 1fr); column-gap: 10px; padding: 12px 16px;
            border: 1px solid var(--moxi-border-strong); border-radius: var(--moxi-radius-lg);
            background: var(--moxi-bg-raised); font-size: 14px; }
  .notice > .mk { display: inline-flex; align-items: center; height: 20px; }
  .notice[data-kind="failure"] > .mk { color: var(--moxi-state-failed); }
  .notice > .words { min-width: 0; overflow-wrap: anywhere; }
  .notice .sum { font-weight: 600; line-height: 20px; }
  .notice .more { margin-top: 2px; font-size: var(--moxi-font-size-sm); line-height: 18px; color: var(--moxi-text-dim); }
  .notice .more a { color: var(--moxi-text-dim); }
  .cmd { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 10px; margin-top: 6px; }
  .cmd .w { color: var(--moxi-text-dim); }
  .cmd.only { color: var(--moxi-text); }
  .folded, .rest { padding: 8px 2px 0; font-size: var(--moxi-font-size-sm); line-height: 18px; color: var(--moxi-text-dim); }
  .folded { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 8px; }
  /* Installed: one table, the name first in the text colour, the rest dim. Columns are
     never sized by their content; a narrow box drops What it is, then Version, and the
     opened row says what they said. The card at 720 px and under shows every cell. */
  .mods { --moxi-row-columns: minmax(0, 1.4fr) minmax(0, 3fr) minmax(0, 1.8fr) minmax(0, 1fr); }
  .mods [slot="cell"].c-name { color: var(--moxi-text); }
  .mods .c-ver code { color: var(--moxi-text-dim); }
  .mods moxi-ui-row.stale [slot="cell"] { color: var(--moxi-text-dim); }
  .notices + .moxi-box { margin-top: 8px; }
  .det .r.if-what, .det .r.if-ver { display: none; }
  @media (min-width: 721px) {
    @container (max-width: 959px) {
      .mods { --moxi-row-columns: minmax(0, 1.4fr) minmax(0, 1.8fr) minmax(0, 1fr); }
      .mods .c-what { display: none; }
      .det .r.if-what { display: grid; }
    }
    @container (max-width: 599px) {
      .mods { --moxi-row-columns: minmax(0, 1fr) minmax(0, 1fr); }
      .mods .c-ver { display: none; }
      .det .r.if-ver { display: grid; }
    }
  }
  .verdict.failing { color: var(--moxi-text); font-weight: 600; }
  .check { padding: 5px 0; }
  .check .l { display: flex; justify-content: space-between; align-items: baseline; gap: 18px; }
  .check .l > :first-child { min-width: 0; overflow-wrap: anywhere; }
  .check .l > :last-child { flex: none; }
  .check .l .moxi-state { align-items: flex-start; }
  .check .l .mk { display: inline-flex; flex: none; align-items: center; height: 20px; }
  .check .more { padding-left: 18px; font-size: var(--moxi-font-size-sm); line-height: 18px; color: var(--moxi-text-dim); }
  .check .more a { color: var(--moxi-text-dim); }
  .check .more button.text { font-size: var(--moxi-font-size-sm); }
  /* An opened row: a dim label at the left of each line, its words kept whole. */
  .det { padding: 4px 0 0; font-size: 14px; }
  .det .r { display: grid; grid-template-columns: 88px minmax(0, 1fr); gap: 0 8px; padding: 2px 0; }
  .det .k { color: var(--moxi-text-dim); font-size: var(--moxi-font-size-sm); line-height: 20px; overflow-wrap: normal; }
  .det .f { min-width: 0; color: var(--moxi-text); }
  .det .f > .top { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: baseline; gap: 2px 18px; }
  .det .f > .top > .right { margin-left: auto; font-size: var(--moxi-font-size-sm); }
  .det .pair { display: grid; grid-template-columns: minmax(6em, max-content) minmax(0, 1fr); gap: 0 14px; }
  .det .pair > :first-child { overflow-wrap: anywhere; }
  .det .links { display: flex; flex-wrap: wrap; gap: 2px 18px; padding: 6px 0 0 96px; font-size: var(--moxi-font-size-sm); }
  .det .blocks { padding: 6px 0 0; }
  .det .blocks .placed { display: grid; gap: 10px; }
  .det .blocks[data-held] { min-height: 100vh; }
  .det .blocks[data-held] .placed { visibility: hidden; }
  .det .blocks .bt { color: var(--moxi-text-dim); font-size: var(--moxi-font-size-sm); line-height: 18px; margin-bottom: 4px; }
  .det .blocks p.reading { color: var(--moxi-text-dim); }
  /* Could add, opened: each module or extra a line of the box. */
  .add { padding: 10px 16px; border-top: 1px solid var(--moxi-border); font-size: 14px; }
  .add .nm { font-weight: 600; }
  .add .more { font-size: var(--moxi-font-size-sm); line-height: 18px; color: var(--moxi-text-dim); }
  p.tail { padding: 0 2px; color: var(--moxi-text-dim); }
`;

export class ModulesPage extends LitElement {
  static styles = [kitStyles, STYLES];

  static properties = {
    route: { type: String },
    value: { state: true },
    checks: { state: true },
    checksIn: { state: true },
    catalogue: { state: true },
    servers: { state: true },
    serversIn: { state: true },
    open: { state: true },
    allChecks: { state: true },
    allServers: { state: true },
    add: { state: true },
    missing: { state: true },
    own: { state: true },
    asking: { state: true },
    pressed: { state: true },
    warningsShown: { state: true },
    copied: { state: true },
    showing: { state: true },
  };

  route = "modules";
  value: ModulesValue | null = null;
  checks: Checks | null = null;
  /** Whether the kept run's first answer is in, from the topic or the read. */
  checksIn = false;
  catalogue: CatalogueValue | null = null;
  servers: unknown = null;
  serversIn = false;
  /** The module whose row is open, or null. */
  open: string | null = null;
  /** Whether the open row lists every check, past eight passing. */
  allChecks = false;
  /** Whether ui's open row lists its servers. */
  allServers = false;
  /** Whether Could add is shown. */
  add = false;
  /** The module an address named that the listing does not hold. */
  missing: string | null = null;
  /** The open row's own doctor run, from `Check <name>`. */
  own: OwnCheck | null = null;
  /** True from `Check again` until the shell answers. */
  asking = false;
  /** What a press that got no 200 says, or "". */
  pressed = "";
  /** Whether the folded warnings are shown, past five. */
  warningsShown = false;
  copied: string | null = null;
  showing: Showing | null = null;

  #desk = !gateway();
  #waited = new WaitClock(READING_AFTER_MS);
  #stops: Array<() => void> = [];
  #stopServers: (() => void) | null = null;
  /** The address the page was placed with, until the first `ui.modules` decides it. */
  #pending: string | null = null;
  #catalogueAt: string | null | undefined = undefined;
  /** The open row's part last shown, which its address names. */
  #part: Shown = null;
  #copiedTimer: ReturnType<typeof setTimeout> | undefined;
  #marks: MutationObserver | null = null;
  #shownAgain = (): void => {
    if (document.visibilityState === "visible") void this.#readChecks();
  };

  connectedCallback(): void {
    super.connectedCallback();
    this.#pending = (this.getAttribute("route") ?? this.route ?? "modules").replace(/^\/+|\/+$/g, "");
    this.#waited.start(() => this.requestUpdate());
    this.#stops.push(subscribe("ui", "modules", (data) => this.#takeModules(data)));
    this.#stops.push(subscribe("ui", "checks", (data) => this.#takeChecks(data)));
    document.addEventListener("visibilitychange", this.#shownAgain);
    this.#marks = new MutationObserver(() => this.showing?.hold.reading(readsOut()));
    this.#marks.observe(markedRoot(), { attributes: true, attributeFilter: [READING_MARK] });
    void this.#readChecks();
  }

  disconnectedCallback(): void {
    super.disconnectedCallback();
    for (const stop of this.#stops) stop();
    this.#stops = [];
    this.#serversOff();
    this.#endShow();
    this.#waited.stop();
    this.#marks?.disconnect();
    this.#marks = null;
    document.removeEventListener("visibilitychange", this.#shownAgain);
    clearTimeout(this.#copiedTimer);
  }

  // --- reads -----------------------------------------------------------------------------

  #takeModules(data: unknown): void {
    if (!isModules(data)) return;
    this.value = data;
    if (this.#pending !== null) {
      const route = this.#pending;
      this.#pending = null;
      const opened = openedBy(route, this.#listed());
      this.missing = opened.missing;
      if (opened.add && this.#desk) this.add = true;
      if (opened.open !== null) this.#openRow(opened.open, opened.shown, false);
    }
    const at = data.at ?? null;
    if (this.#desk && at !== this.#catalogueAt) {
      this.#catalogueAt = at;
      void this.#readCatalogue();
    }
  }

  #takeChecks(data: unknown): void {
    if (!isChecks(data)) return;
    this.checks = data;
    this.checksIn = true;
  }

  /** The kept run, from the route that starts a new one when it is old. */
  async #readChecks(): Promise<void> {
    const answer = await api("ui", "api/checks");
    if (answer.status === 200 && this.isConnected) this.#takeChecks(answer.data);
  }

  async #readCatalogue(): Promise<void> {
    const answer = await api("ui", "api/catalogue");
    if (!this.isConnected) return;
    if (answer.status === 200 && isCatalogue(answer.data)) this.catalogue = answer.data;
  }

  #serversOn(): void {
    if (this.#stopServers !== null) return;
    this.serversIn = false;
    this.#stopServers = subscribe("ui", "servers", (data) => {
      this.servers = data;
      this.serversIn = true;
    });
  }

  #serversOff(): void {
    this.#stopServers?.();
    this.#stopServers = null;
    this.servers = null;
    this.serversIn = false;
  }

  /** The modules the current `ui.modules` lists, or null before the first value. */
  #listed(): Set<string> | null {
    return this.value === null ? null : new Set(this.value.modules.map((mod) => mod.name));
  }

  // --- acts ------------------------------------------------------------------------------

  async #again(): Promise<void> {
    this.asking = true;
    this.pressed = "";
    const answer = await api("ui", "api/checks/run", {});
    this.asking = false;
    if (answer.status === 200) this.#takeChecks(answer.data);
    else this.pressed = pressFailure(answer.status);
  }

  async #checkOne(module: string): Promise<void> {
    const at = this.checks?.at ?? null;
    this.own = { busy: true, at, rows: [], error: null };
    const answer = await api("ui", `api/doctor?module=${encodeURIComponent(module)}`);
    if (this.open !== module || this.own?.busy !== true) return;
    const data = answer.data as { rows?: unknown; error?: unknown } | null;
    if (answer.status === 200 && Array.isArray(data?.rows)) {
      this.own = { busy: false, at, rows: data.rows, error: typeof data.error === "string" && data.error ? data.error : null };
    } else {
      this.own = { busy: false, at, rows: [], error: doctorFailure(answer.status, answer.data) };
    }
  }

  async #copy(text: string): Promise<void> {
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      return;
    }
    this.copied = text;
    clearTimeout(this.#copiedTimer);
    this.#copiedTimer = setTimeout(() => { this.copied = null; }, COPIED_MS);
  }

  /** Writes the page's address for what is open now. */
  #address(): void {
    try {
      setAddress("ui", routeOf(this.open, this.open === null ? null : this.#part, this.add));
    } catch {
      // ui's panel is not the one shown: there is no address of the page's to write.
    }
  }

  /** Opens `name`'s row, closing what was open, with `shown` drawn in it. */
  #openRow(name: string, shown: Shown, write = true): void {
    this.#endShow();
    if (this.open !== name) this.own = null;
    this.open = name;
    this.add = false;
    this.missing = null;
    this.allChecks = shown === "checks";
    this.allServers = shown === "servers";
    this.#part = shown;
    if (name === "ui") this.#serversOn();
    else this.#serversOff();
    if (shown === "components") this.#startShow(name);
    if (write) this.#address();
  }

  #closeRow(): void {
    this.#endShow();
    this.#serversOff();
    this.open = null;
    this.own = null;
    this.#address();
  }

  #toggleRow(name: string): void {
    if (this.open === name) this.#closeRow();
    else this.#openRow(name, null);
  }

  /** `Show` or `Hide` on one part of the open row. The address names the part last shown
   * that still is. */
  #toggleShown(part: Exclude<Shown, null>): void {
    if (this.open === null) return;
    let on: boolean;
    if (part === "components") {
      on = this.showing === null;
      if (on) this.#startShow(this.open);
      else this.#endShow();
    } else if (part === "checks") {
      on = this.allChecks = !this.allChecks;
    } else {
      on = this.allServers = !this.allServers;
    }
    if (on) this.#part = part;
    else if (this.#part === part) {
      this.#part = this.showing !== null ? "components" : this.allServers ? "servers" : this.allChecks ? "checks" : null;
    }
    this.#address();
  }

  #toggleAdd(): void {
    if (this.add) {
      this.add = false;
    } else {
      this.#endShow();
      this.#serversOff();
      this.open = null;
      this.own = null;
      this.add = true;
    }
    this.missing = null;
    this.#address();
  }

  #go(module: string, route: string) {
    return (event: MouseEvent): void => {
      if (!plainClick(event)) return;
      event.preventDefault();
      navigate(module, route);
    };
  }

  #openFrom(name: string) {
    return (event: MouseEvent): void => {
      if (!plainClick(event)) return;
      event.preventDefault();
      this.#openRow(name, null);
    };
  }

  // --- a Show's blocks -------------------------------------------------------------------

  /** Begins the hold on `module`'s blocks; they are placed once the area is drawn. */
  #startShow(module: string): void {
    this.#endShow();
    const blocks = componentsView(module, this.value)?.blocks ?? [];
    const waited = new WaitClock(READING_AFTER_MS);
    const showing: Showing = {
      module, waited, current: true, placed: false,
      hold: new BlockHold(blocks.length, Math.max(1, readsOut()), () => {
        showing.waited.stop();
        this.requestUpdate();
      }, (fn, ms) => setTimeout(fn, ms)),
    };
    waited.start(() => this.requestUpdate());
    this.showing = showing;
  }

  /** `Hide`, `Close` or another row opened: the hold ends and the blocks go. */
  #endShow(): void {
    const showing = this.showing;
    if (showing === null) return;
    showing.current = false;
    showing.hold.stop();
    showing.waited.stop();
    this.showing = null;
  }

  protected updated(): void {
    const showing = this.showing;
    if (showing === null || showing.placed) return;
    // The blocks go in an element of their own: the `Reading…` part beside it is Lit's, and
    // what Lit draws there never reaches past it.
    const area = this.renderRoot.querySelector<HTMLElement>(".blocks > .placed");
    if (area === null) return;
    showing.placed = true;
    const blocks = componentsView(showing.module, this.value)?.blocks ?? [];
    void placeBlocks(area, blocks, {
      current: () => showing.current,
      card: blockCard,
      ended: () => showing.hold.ended(),
    });
    showing.hold.reading(readsOut());
  }

  // --- drawing ---------------------------------------------------------------------------

  render() {
    if (this.value === null || !this.checksIn) {
      return this.#waited.waitedMs() >= READING_AFTER_MS
        ? html`<div class="moxi-page"><p class="state" data-line="reading">Reading…</p></div>` : nothing;
    }
    const tail = [this.missing !== null ? missingLine(this.missing) : "", this.#desk ? catalogueFailure(this.catalogue) : ""]
      .filter(Boolean);
    return html`<div class="moxi-page">
        ${this.#header()}
        ${this.#health()}
        ${this.#installed()}
        ${this.#desk ? this.#couldAdd() : nothing}
        ${tail.map((text) => html`<p class="tail" data-line="tail">${text}</p>`)}
      </div>`;
  }

  /** The page's name, its counts, and at the right when the kept run was made and `Check
   * again`, on the desk only and not while a run goes. */
  #header() {
    const view = healthView(this.checks, this.#listed(), times);
    const busy = this.asking || this.checks?.running === true;
    const again = this.#desk && view.checkAgain && !busy;
    const acts = [
      view.right ? html`<span data-line="checked">${view.right}</span>` : nothing,
      again ? html`<button type="button" class="moxi-button moxi-small" data-action="check-again"
          @click=${() => void this.#again()}>Check again</button>` : nothing,
      this.pressed ? html`<span data-line="pressed">${this.pressed}</span>` : nothing,
    ];
    const parts = modulesSummary(this.value, this.checks);
    return html`<header class="moxi-header">
      <div>
        <h1 class="moxi-title">Modules</h1>
        <p class="moxi-summary" data-line="summary">${parts.map((part, at) => html`${at ? " · " : ""}<b>${part.figure}</b>${part.text}`)}</p>
      </div>
      <div class="moxi-header-acts">${acts}</div>
    </header>`;
  }

  /** A section's head: its icon and name, then its count as a chip when it has one. */
  #head(id: string, icon: string, title: string, chip: string | null = null) {
    return html`<div class="moxi-section-head"><h2 id=${id}><moxi-ui-icon name=${icon}></moxi-ui-icon>${title}</h2>${chip !== null
      ? html`<span class="moxi-chip moxi-count" data-line="count">${chip}</span>` : nothing}</div>`;
  }

  /** A plain mark, or nothing for none. */
  #mark(state: string | null) {
    return state === null ? nothing : html`<moxi-ui-mark plain state=${state}></moxi-ui-mark>`;
  }

  #health() {
    const view = healthView(this.checks, this.#listed(), times);
    return html`<section class="moxi-section" data-group="health" aria-labelledby="modules-health">
      ${this.#head("modules-health", "about", "Health")}
      <div class="moxi-box line" data-line="health">${this.#mark(healthMark(this.checks))}<span>${view.parts.map((part) => part.heavy
        ? html`<span class="heavy">${part.text}</span>` : part.text)}</span></div>
      ${view.problems.length > 0 ? html`<div class="notices">${view.problems.map((problem) => this.#notice(problem))}</div>` : nothing}
      ${view.folded !== null ? html`<div class="folded" data-line="folded"><span>${view.folded.text}</span><button type="button"
          class="moxi-button moxi-quiet moxi-small" data-action="show-warnings" aria-expanded=${this.warningsShown ? "true" : "false"}
          @click=${() => { this.warningsShown = !this.warningsShown; }}>${this.warningsShown ? "Hide" : "Show"}<moxi-ui-icon
          name="chevron"></moxi-ui-icon></button></div>
        ${this.warningsShown ? html`<div class="notices">${view.folded.problems.map((problem) => this.#notice(problem))}</div>`
          : nothing}` : nothing}
      ${view.foot ? html`<p class="rest" data-line="rest">${view.foot}</p>` : nothing}
    </section>`;
  }

  /** The module's name in a problem's line: a link that opens its row, when it has one. */
  #who(problem: Problem) {
    return problem.link !== null
      ? html`<a href=${`/m/ui/${problem.link}`} data-line="module" @click=${this.#openFrom(problem.module)}>${problem.who}</a>`
      : html`<span data-line="module">${problem.who}</span>`;
  }

  /** A fix: its words, dim before its command or alone in the text colour, and the command
   * (or a fix given whole) as code with `Copy`, which copies that alone. */
  #fix(problem: Problem) {
    const { words, code } = fixView(problem);
    if (code === null) return words ? html`<p class="cmd only" data-line="fix-words">${words}</p>` : nothing;
    return html`<p class="cmd">${words ? html`<span class="w" data-line="fix-words">${words}</span>` : nothing}<code
      >${code}</code><button type="button" class="moxi-button moxi-quiet moxi-small" data-action="copy"
      aria-label=${`Copy the fix for ${problem.name}`} @click=${() => void this.#copy(code)}>${this.copied === code
        ? "Copied" : "Copy"}</button></p>`;
  }

  /** One failing or warning check under Health, as a notice: its sentence, or its detail
   * when it has none, at 600; dim, its module, its name, its detail when the first line
   * was its sentence, and whether it fails or warns; its fix. On the phone, its module
   * and name at 600. */
  #notice(problem: Problem) {
    const kind = problemKind(problem);
    const state = html`<span class=${problem.failing ? "heavy" : ""} data-line="state">${problem.failing ? "failing" : "warning"}</span>`;
    const mark = kind === "failure" ? html`<moxi-ui-icon name="problem"></moxi-ui-icon>`
      : html`<moxi-ui-mark plain state="yours"></moxi-ui-mark>`;
    const key = `${problem.module}.${problem.name}`;
    const first = firstLine(problem);
    if (!this.#desk || first === null) {
      return html`<div class="notice" data-check=${key} data-kind=${kind}><span class="mk">${mark}</span><div class="words">
        <p class="sum">${this.#who(problem)}<span class="sep">·</span>${problem.name}</p>
        <p class="more">${state}</p></div></div>`;
    }
    const detail = dimDetail(problem);
    return html`<div class="notice" data-check=${key} data-kind=${kind}><span class="mk">${mark}</span><div class="words">
      <p class="sum">${first}</p>
      <p class="more">${this.#who(problem)}<span class="sep">·</span>${problem.name}${detail !== null
        ? html`<span class="sep">·</span><span data-line="detail">${detail}</span>` : nothing}<span class="sep">·</span>${state}</p>
      ${this.#fix(problem)}
    </div></div>`;
  }

  /** One failing or warning check in an opened row: a line with its mark, its sentence (or
   * its detail when it has none) and state; dim under it its name, its detail when the
   * first line was its sentence, and its fix. On the phone, its name. */
  #problem(problem: Problem) {
    const state = html`<span class=${problem.failing ? "heavy" : "moxi-need"}>${problem.failing ? "failing" : "warning"}</span>`;
    const key = `${problem.module}.${problem.name}`;
    const mark = html`<span class="mk">${this.#mark(problem.failing ? "failed" : "yours")}</span>`;
    const first = firstLine(problem);
    if (!this.#desk || first === null) {
      return html`<div class="check" data-check=${key}><div class="l"><span class="moxi-state">${mark}<span>${problem.name}</span></span>${state}</div></div>`;
    }
    const detail = dimDetail(problem);
    const fix = fixView(problem);
    return html`<div class="check" data-check=${key}>
      <div class="l"><span class="moxi-state">${mark}<span>${first}</span></span>${state}</div>
      <div class="l more"><span>${problem.name}${detail !== null ? html`<span class="sep">·</span><span
        data-line="detail">${detail}</span>` : nothing}</span><span></span></div>
      ${fix.words || fix.code ? html`<div class="more">${this.#fix(problem)}</div>` : nothing}
    </div>`;
  }

  /** Installed: one box, one table, a row each, keyed by name: a row that a new verdict
   * moves keeps its element, so its opened lines and the blocks a `Show` placed in it stay.
   * A listing that failed says so over the last good rows, which stay dim. */
  #installed() {
    const value = this.value as ModulesValue;
    const rows = installedRows(value, this.checks);
    const stale = Boolean(value.error);
    const count = value.modules.length + (value.core ? 1 : 0);
    return html`<section class="moxi-section" data-group="installed" aria-labelledby="modules-installed">
      ${this.#head("modules-installed", "project", "Installed", String(count))}
      ${value.error ? html`<div class="notices failed"><div class="notice" data-kind="failure" data-line="error"><span class="mk"><moxi-ui-icon
          name="problem"></moxi-ui-icon></span><div class="words"><p class="sum">${value.error}</p></div></div></div>` : nothing}
      ${rows.length === 0 ? html`<moxi-ui-empty icon="project" line="No module is listed."></moxi-ui-empty>` : html`<div
        class="moxi-box">
        <div class="moxi-table mods" role="table" aria-labelledby="modules-installed">
          <div class="moxi-labels" role="row">
            <div role="columnheader" class="c-name">Module</div>
            <div role="columnheader" class="c-what">What it is</div>
            <div role="columnheader" class="c-state">State</div>
            <div role="columnheader" class="c-ver">Version</div>
            <div role="columnheader"><span class="moxi-visually-hidden">Open</span></div>
          </div>
          ${repeat(rows, (row) => row.name, (row) => this.#row(row, stale))}
        </div></div>`}
    </section>`;
  }

  #row(row: InstalledRow, stale: boolean) {
    const open = this.open === row.name;
    const verdict = row.verdict;
    const words = verdict === null ? nothing : html`<span class="moxi-state">${this.#mark(verdictMark(row.name, this.checks))}<span
      class=${verdict.weight === "heavy" ? "verdict failing" : verdict.weight === "text" ? "verdict moxi-need" : "verdict"}
      data-line="verdict">${verdict.text}</span></span>`;
    return html`<moxi-ui-row class=${stale ? "item stale" : "item"} layout="table" toggles name=${moduleWords(row.name)}
        data-module=${row.name} data-open=${open ? "true" : "false"} ?open=${open}
        @moxi-row-toggle=${() => this.#toggleRow(row.name)}>
      <div slot="cell" role="cell" class="c-name" data-line="name">${row.name}</div>
      <div slot="cell" role="cell" class="c-what" data-line="summary">${row.line}</div>
      <div slot="cell" role="cell" class="c-state">${words}</div>
      <div slot="cell" role="cell" class="c-ver" data-label="Version">${row.version
        ? html`<code data-line="version">${row.version}</code>` : nothing}</div>
      ${open ? this.#openLines(row) : nothing}
    </moxi-ui-row>`;
  }

  /** The open row's lines, each only when its fact is there; ui's once `ui.servers`' first
   * value is in, so they draw in one step. What it is and Version lead them while a narrow
   * box leaves their columns out; What it is always, with the whole summary, when the
   * table shows the short line. */
  #openLines(row: InstalledRow) {
    const name = row.name;
    if (name === "ui" && !this.serversIn) return html`<div class="det" data-part="opened" data-waiting></div>`;
    const servers = name === "ui" ? serversView(this.servers, times) : null;
    const requires = requiresLine(name, this.value, this.checks);
    const usedBy = usedByLine(name, this.value);
    const comps = componentsView(name, this.value);
    const foot = this.#desk ? footItems(name, this.value) : [];
    return html`<div class="det" data-part="opened">
      ${row.summary ? html`<div class=${row.line === row.summary ? "r if-what" : "r"} data-line="What it is"><span class="k">What it is</span><div class="f">
        <p>${row.summary}</p></div></div>` : nothing}
      ${row.version ? html`<div class="r if-ver" data-line="Version"><span class="k">Version</span><div class="f">
        <p><code>${row.version}</code></p></div></div>` : nothing}
      ${this.#desk ? this.#checks(name) : this.#phoneChecks(name)}
      ${servers !== null ? html`<div class="r" data-line="Servers"><span class="k">Servers</span><div class="f">
          <div class="top"><span>${servers.line}<span class="sep">·</span><button type="button" class="text" data-action="show-servers"
            aria-expanded=${this.allServers ? "true" : "false"}
            @click=${() => this.#toggleShown("servers")}>${this.allServers ? "Hide" : "Show"}</button></span></div>
          ${this.allServers ? servers.lines.map((line) => html`<div class="pair" data-server=${line.label}>
            <span class=${line.heavy ? "heavy" : "d"}>${line.label}</span><span class=${line.heavy ? "heavy" : ""}>${line.text}</span>
          </div>`) : nothing}
        </div></div>` : nothing}
      ${requires !== null ? html`<div class="r" data-line="Requires"><span class="k">Requires</span><div class="f">
        <p>${requires}</p></div></div>` : nothing}
      ${usedBy !== null ? html`<div class="r" data-line="Used by"><span class="k">Used by</span><div class="f">
        <p>${usedBy}</p></div></div>` : nothing}
      ${foot.length ? html`<div class="links" data-part="foot">${foot.map((item) => this.#footItem(item))}</div>` : nothing}
      ${comps !== null ? this.#components(name, comps) : nothing}
    </div>`;
  }

  #footItem(item: FootItem) {
    if (item.module === undefined) return html`<span class="d" data-line="foot">${item.text}</span>`;
    const module = item.module;
    const route = item.route ?? "";
    return html`<a href=${`/m/${module}/${route}`} data-line="foot" @click=${this.#go(module, route)}>${item.text}</a>`;
  }

  /** Checks and Not in use at the desk. */
  #checks(name: string) {
    const view = checksView(name, this.checks, this.own, true);
    const all = this.allChecks;
    const act = view.act === null ? nothing : this.own?.busy
      ? html`<span class="right d" role="status">${view.act}</span>`
      : html`<button type="button" class="right moxi-button moxi-small" data-action="check-one"
          @click=${() => void this.#checkOne(name)}>${view.act}</button>`;
    const listPassing = view.folded === null || all;
    const anything = view.heading !== null || view.problems.length > 0 || view.passing.length > 0 || view.notInUse.length > 0;
    if (!anything && view.act === null) return nothing;
    const notInUse = listPassing && view.notInUse.length > 0 ? html`<div class="r" data-line="Not in use"><span
        class="k">Not in use</span><div class="f">${this.#pairs(view.notInUse)}</div></div>` : nothing;
    return html`<div class="r" data-line="Checks"><span class="k">Checks</span><div class="f">
        <div class="top">${view.heading !== null ? html`<span class="d" data-line="own">${view.heading}</span>` : html`<span></span>`}${act}</div>
        ${view.error !== null ? html`<p class="d" data-line="own-error">${view.error}</p>` : nothing}
        ${view.problems.map((problem) => this.#problem(problem))}
        ${view.folded !== null ? html`<p class="d" data-line="passing">${view.folded}<span class="sep">·</span><button type="button"
            class="text" data-action="show-checks" aria-expanded=${all ? "true" : "false"}
            @click=${() => this.#toggleShown("checks")}>${all ? "Hide" : "Show"}</button></p>` : nothing}
        ${listPassing ? this.#pairs(view.passing) : nothing}
      </div></div>
      ${notInUse}`;
  }

  #pairs(lines: CheckLine[]) {
    return lines.map((line) => html`<div class="pair" data-row=${line.name}><span>${line.name}</span><span
      class="d">${line.detail ?? ""}</span></div>`);
  }

  /** The phone's Checks: one line of counts. */
  #phoneChecks(name: string) {
    const parts = phoneCounts(name, this.checks);
    if (parts.length === 0) return nothing;
    return html`<div class="r" data-line="Checks"><span class="k">Checks</span><div class="f"><p>${parts.map((part, at) => html`${at
      ? ", " : ""}<span class=${part.weight === "heavy" ? "heavy" : part.weight === "dim" ? "d" : ""}>${part.text}</span>`)}</p></div></div>`;
  }

  #components(name: string, comps: NonNullable<ReturnType<typeof componentsView>>) {
    const showing = this.showing !== null && this.showing.module === name ? this.showing : null;
    const held = showing !== null && showing.hold.held;
    return html`<div class="r" data-line="Components"><span class="k">Components</span><div class="f">
        <div class="top"><span>${comps.titles}</span>${comps.blocks.length ? html`<button type="button" class="right text"
          data-action="show-components" aria-expanded=${showing !== null ? "true" : "false"}
          @click=${() => this.#toggleShown("components")}>${showing !== null ? "Hide" : "Show"}</button>` : nothing}</div>
        ${comps.refused.map((text) => html`<p class="d">${text}</p>`)}
      </div></div>
      ${showing !== null ? html`<div class="blocks" ?data-held=${held}>${held && showing.waited.waitedMs() >= READING_AFTER_MS
          ? html`<p class="reading" data-line="reading">Reading…</p>` : nothing}<div class="placed"></div></div>` : nothing}`;
  }

  #couldAdd() {
    const offer = couldAdd(this.catalogue, this.value);
    if (offer === null) return nothing;
    return html`<section class="moxi-section" data-group="add" aria-labelledby="modules-add">
      ${this.#head("modules-add", "add", "Could add")}
      <div class="moxi-box">
        <div class="line" data-line="add"><span>${offer.line}</span><button type="button" class="moxi-button moxi-quiet moxi-small"
          data-action="show-add" aria-expanded=${this.add ? "true" : "false"} @click=${() => this.#toggleAdd()}
          >${this.add ? "Hide" : "Show"}<moxi-ui-icon name="chevron"></moxi-ui-icon></button></div>
        ${this.add ? html`
          ${offer.modules.map((mod) => html`<div class="add" data-add=${mod.name}>
            <p class="nm">${mod.name}</p>
            ${mod.summary ? html`<p class="more">${mod.summary}</p>` : nothing}
            ${mod.with.map((text) => html`<p class="more">${text}</p>`)}
            ${this.#command(mod.install)}
            ${mod.also ? html`<p class="more" data-line="brings">${mod.also}</p>` : nothing}
          </div>`)}
          ${offer.extras.map((extra) => html`<div class="add" data-add=${`${extra.module}[${extra.extra}]`}>
            <p class="nm">${extra.title}</p>
            ${extra.sentence ? html`<p class="more">${extra.sentence}</p>` : nothing}
            ${this.#command(extra.install)}
          </div>`)}` : nothing}
      </div>
    </section>`;
  }

  #command(text: string) {
    if (!text) return nothing;
    return html`<p class="cmd"><code>${text}</code><button type="button" class="moxi-button moxi-quiet moxi-small" data-action="copy"
      aria-label=${`Copy ${text}`} @click=${() => void this.#copy(text)}>${this.copied === text ? "Copied" : "Copy"}</button></p>`;
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, ModulesPage);
