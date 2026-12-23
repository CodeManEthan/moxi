// <moxi-ui-modules>: the Modules page, which <moxi-ui-page> places for the route `modules`
// and every route under it. Three groups in the house's label-and-rows shape: Health, the
// kept doctor run's problems worst first with the fix beside each; Installed, one
// <moxi-ui-row> per installed module, the core first among equals, by verdict then name;
// and Could add, the modules and extras a person could install, at the desk only.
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
import { api, gateway, navigate, setAddress, subscribe, times, WaitClock } from "/m/ui/client.js";

import { placeBlocks } from "./blocks.ts";
import type { Block } from "./blocks.ts";
import type { Checks } from "./health-model.ts";
import {
  BlockHold, catalogueFailure, checksView, componentsView, couldAdd, doctorFailure, footItems, healthView,
  installedCount, installedRows, missingLine, moduleWords, openedBy, phoneCounts, pressFailure,
  requiresLine, routeOf, serversView, usedByLine,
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
  :host { display: block; min-width: 0; font-size: 14px; color: var(--moxi-text); }
  * { box-sizing: border-box; }
  p { margin: 0; overflow-wrap: anywhere; }
  code { font: 12px/18px var(--moxi-font-mono); color: var(--moxi-text); overflow-wrap: anywhere; }
  a { color: var(--moxi-text); text-decoration: none; }
  a:hover { text-decoration: underline; }
  button { padding: 0; margin: 0; border: 0; background: none; color: var(--moxi-text); font: inherit; cursor: pointer; }
  button:hover:not(:disabled) { text-decoration: underline; }
  :focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: 2px; }
  .d { color: var(--moxi-text-dim); }
  .heavy { font-weight: 600; }
  .sep { margin: 0 8px; color: var(--moxi-text-dim); }
  p.state { padding: 7px 2px; color: var(--moxi-text-dim); }
  /* The house's list: a dim label at the left of each group, its rows at the right, a rule
     between groups. No accent, and no colour for bad news. */
  .grps { border-top: 1px solid var(--moxi-border); }
  .grp { display: grid; grid-template-columns: 96px minmax(0, 1fr); border-bottom: 1px solid var(--moxi-border);
         padding: 5px 2px; }
  .gk { color: var(--moxi-text-dim); padding-top: 7px; overflow-wrap: anywhere; }
  .gk small { display: block; font-size: 13px; line-height: 18px; margin-top: 3px; }
  .gl { min-width: 0; }
  @media (max-width: 720px) {
    .grp { display: block; padding: 4px 0 6px; }
    .gk { display: flex; justify-content: space-between; align-items: baseline; gap: 14px; padding-top: 9px;
          font-size: 13px; }
    .gk small { margin-top: 0; }
  }
  .line { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: baseline; gap: 2px 18px;
          padding: 7px 0; line-height: 20px; }
  .line > :first-child { min-width: 0; overflow-wrap: anywhere; }
  .line > .right { margin-left: auto; color: var(--moxi-text-dim); font-size: 13px; }
  .line > .right button { color: var(--moxi-text); }
  .check { padding: 5px 0; }
  .check .l { display: flex; justify-content: space-between; align-items: baseline; gap: 18px; }
  .check .l > :first-child { min-width: 0; overflow-wrap: anywhere; }
  .check .l > :last-child { flex: none; }
  .check .more { font-size: 13px; line-height: 18px; color: var(--moxi-text-dim); }
  .check .more a { color: var(--moxi-text-dim); }
  .check .more button { font-size: 13px; color: var(--moxi-text); }
  .foot { padding: 4px 0 7px; font-size: 13px; line-height: 18px; color: var(--moxi-text-dim); }
  .foot button { color: var(--moxi-text); }
  moxi-ui-row > .ver { font-size: 13px; color: var(--moxi-text-dim); margin-left: 14px; }
  moxi-ui-row > button.do { font-size: 13px; line-height: 18px; color: var(--moxi-text-dim); margin-left: 14px; }
  moxi-ui-row > button.do:hover { color: var(--moxi-text); }
  /* An opened row: a dim label at the left of each line, its words kept whole. */
  .det { padding: 4px 0 8px; border-top: 1px solid var(--moxi-border); margin-top: 2px; }
  .det .r { display: grid; grid-template-columns: 88px minmax(0, 1fr); gap: 0 8px; padding: 2px 0; }
  .det .k { color: var(--moxi-text-dim); font-size: 13px; line-height: 20px; overflow-wrap: normal; }
  .det .f { min-width: 0; }
  .det .f > .top { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: baseline; gap: 2px 18px; }
  .det .f > .top > .right { margin-left: auto; font-size: 13px; }
  .det .pair { display: grid; grid-template-columns: minmax(6em, max-content) minmax(0, 1fr); gap: 0 14px; }
  .det .pair > :first-child { overflow-wrap: anywhere; }
  .det .links { display: flex; flex-wrap: wrap; gap: 2px 18px; padding: 6px 0 0 96px; font-size: 13px; }
  .det .blocks { padding: 6px 0 0; }
  .det .blocks .placed { display: grid; gap: 10px; }
  .det .blocks[data-held] { min-height: 100vh; }
  .det .blocks[data-held] .placed { visibility: hidden; }
  .det .blocks .bt { color: var(--moxi-text-dim); font-size: 13px; line-height: 18px; margin-bottom: 4px; }
  .det .blocks p.reading { color: var(--moxi-text-dim); }
  .add { padding: 5px 0; }
  .add .more { font-size: 13px; line-height: 18px; color: var(--moxi-text-dim); }
  .add .cmd { display: flex; flex-wrap: wrap; align-items: baseline; gap: 0 10px; }
  .add .cmd button { font-size: 13px; }
  p.tail { padding: 10px 2px 0; color: var(--moxi-text-dim); }
`;

export class ModulesPage extends LitElement {
  static styles = STYLES;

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
      return this.#waited.waitedMs() >= READING_AFTER_MS ? html`<p class="state" data-line="reading">Reading…</p>` : nothing;
    }
    const tail = [this.missing !== null ? missingLine(this.missing) : "", this.#desk ? catalogueFailure(this.catalogue) : ""]
      .filter(Boolean);
    return html`<div class="grps">
        ${this.#health()}
        ${this.#installed()}
        ${this.#desk ? this.#couldAdd() : nothing}
      </div>
      ${tail.map((text) => html`<p class="tail" data-line="tail">${text}</p>`)}`;
  }

  #health() {
    const view = healthView(this.checks, this.#listed(), times);
    const desk = this.#desk;
    const busy = this.asking || this.checks?.running === true;
    const right = [view.right ? html`<span data-line="checked">${view.right}</span>` : nothing,
      desk && view.checkAgain && !busy
        ? html`${view.right ? html`<span class="sep">·</span>` : nothing}<button type="button" data-action="check-again"
            @click=${() => void this.#again()}>Check again</button>` : nothing,
      this.pressed ? html`<span class="sep">·</span><span data-line="pressed">${this.pressed}</span>` : nothing];
    return html`<section class="grp" data-group="health"><div class="gk">Health</div><div class="gl">
      <div class="line" data-line="health"><span>${view.parts.map((part) => part.heavy
        ? html`<span class="heavy">${part.text}</span>` : part.text)}</span><span class="right">${right}</span></div>
      ${view.problems.map((problem) => this.#problem(problem, true))}
      ${view.folded !== null ? html`<div class="line d" data-line="folded"><span>${view.folded.text}<span class="sep">·</span><button
          type="button" data-action="show-warnings" aria-expanded=${this.warningsShown ? "true" : "false"}
          @click=${() => { this.warningsShown = !this.warningsShown; }}>${this.warningsShown ? "Hide" : "Show"}</button></span></div>
        ${this.warningsShown ? view.folded.problems.map((problem) => this.#problem(problem, true)) : nothing}` : nothing}
      ${view.foot ? html`<p class="foot" data-line="rest">${view.foot}</p>` : nothing}
    </div></section>`;
  }

  /** One failing or warning check: its detail and state; dim, its module (when `withModule`)
   * and name; its fix and `Copy`. On the phone, one line. */
  #problem(problem: Problem, withModule: boolean) {
    const state = html`<span class=${problem.failing ? "heavy" : ""}>${problem.failing ? "failing" : "warning"}</span>`;
    const who = !withModule ? nothing : problem.link !== null
      ? html`<a href=${`/m/ui/${problem.link}`} data-line="module" @click=${this.#openFrom(problem.module)}>${problem.who}</a><span
          class="sep">·</span>`
      : html`<span data-line="module">${problem.who}</span><span class="sep">·</span>`;
    const key = `${problem.module}.${problem.name}`;
    if (!this.#desk || problem.detail === null) {
      return html`<div class="check" data-check=${key}><div class="l"><span>${who}${problem.name}</span>${state}</div></div>`;
    }
    const fix = problem.fix;
    return html`<div class="check" data-check=${key}>
      <div class="l"><span>${problem.detail}</span>${state}</div>
      <div class="l more"><span>${who}${problem.name}</span><span></span></div>
      ${fix ? html`<div class="l more"><span><code>${fix}</code></span><button type="button" data-action="copy"
        aria-label=${`Copy the fix for ${problem.name}`} @click=${() => void this.#copy(fix)}>${this.copied === fix
          ? "Copied" : "Copy"}</button></div>` : nothing}
    </div>`;
  }

  /** Installed's rows, keyed by name: a row that a new verdict moves keeps its element, so
   * its opened lines and the blocks a `Show` placed in it stay. */
  #installed() {
    const value = this.value as ModulesValue;
    const rows = installedRows(value, this.checks);
    return html`<section class="grp" data-group="installed"><div class="gk">Installed<small
        data-line="count">${installedCount(value)}</small></div><div class="gl">
      ${value.error ? html`<p class="state" data-line="error">${value.error}</p>` : nothing}
      ${rows.length === 0 ? html`<p class="state">No module is listed.</p>` : nothing}
      ${repeat(rows, (row) => row.name, (row) => this.#row(row))}
    </div></section>`;
  }

  #row(row: InstalledRow) {
    const open = this.open === row.name;
    const verdict = row.verdict;
    const where = this.#desk ? row.summary || nothing : nothing;
    const lead = this.#desk ? nothing : row.summary || nothing;
    return html`<div class="item" data-module=${row.name} data-open=${open ? "true" : "false"}>
      <moxi-ui-row name=${row.name} where=${where} lead=${lead} fact=${verdict?.text ?? nothing}
        ?fact-heavy=${verdict?.weight === "heavy"} ?fact-strong=${verdict?.weight === "text"} toggles ?open=${open}
        @moxi-row-toggle=${() => this.#toggleRow(row.name)}>
        ${row.version ? html`<span slot="acts-one" class="ver" data-line="version">${row.version}</span>` : nothing}
        <button type="button" slot="acts-one" class="do" data-action="open" aria-expanded=${open ? "true" : "false"}
          aria-label=${`${open ? "Close" : "Open"} ${moduleWords(row.name)}`}
          @click=${() => this.#toggleRow(row.name)}>${open ? "Close" : "Open"}</button>
        ${open ? this.#openLines(row.name) : nothing}
      </moxi-ui-row>
    </div>`;
  }

  /** The open row's lines, each only when its fact is there; ui's once `ui.servers`' first
   * value is in, so they draw in one step. */
  #openLines(name: string) {
    if (name === "ui" && !this.serversIn) return html`<div class="det" data-part="opened" data-waiting></div>`;
    const servers = name === "ui" ? serversView(this.servers, times) : null;
    const requires = requiresLine(name, this.value, this.checks);
    const usedBy = usedByLine(name, this.value);
    const comps = componentsView(name, this.value);
    const foot = this.#desk ? footItems(name, this.value) : [];
    return html`<div class="det" data-part="opened">
      ${this.#desk ? this.#checks(name) : this.#phoneChecks(name)}
      ${servers !== null ? html`<div class="r" data-line="Servers"><span class="k">Servers</span><div class="f">
          <div class="top"><span>${servers.line}<span class="sep">·</span><button type="button" data-action="show-servers"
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
      : html`<button type="button" class="right" data-action="check-one" @click=${() => void this.#checkOne(name)}>${view.act}</button>`;
    const listPassing = view.folded === null || all;
    const anything = view.heading !== null || view.problems.length > 0 || view.passing.length > 0 || view.notInUse.length > 0;
    if (!anything && view.act === null) return nothing;
    const notInUse = listPassing && view.notInUse.length > 0 ? html`<div class="r" data-line="Not in use"><span
        class="k">Not in use</span><div class="f">${this.#pairs(view.notInUse)}</div></div>` : nothing;
    return html`<div class="r" data-line="Checks"><span class="k">Checks</span><div class="f">
        <div class="top">${view.heading !== null ? html`<span class="d" data-line="own">${view.heading}</span>` : html`<span></span>`}${act}</div>
        ${view.error !== null ? html`<p class="d" data-line="own-error">${view.error}</p>` : nothing}
        ${view.problems.map((problem) => this.#problem(problem, false))}
        ${view.folded !== null ? html`<p class="d" data-line="passing">${view.folded}<span class="sep">·</span><button type="button"
            data-action="show-checks" aria-expanded=${all ? "true" : "false"}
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
        <div class="top"><span>${comps.titles}</span>${comps.blocks.length ? html`<button type="button" class="right"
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
    return html`<section class="grp" data-group="add"><div class="gk">Could add</div><div class="gl">
      <div class="line" data-line="add"><span>${offer.line}<span class="sep">·</span><button type="button" data-action="show-add"
        aria-expanded=${this.add ? "true" : "false"} @click=${() => this.#toggleAdd()}>${this.add ? "Hide" : "Show"}</button></span></div>
      ${this.add ? html`
        ${offer.modules.map((mod) => html`<div class="add" data-add=${mod.name}>
          <p>${mod.name}</p>
          ${mod.summary ? html`<p class="more">${mod.summary}</p>` : nothing}
          ${mod.with.map((text) => html`<p class="more">${text}</p>`)}
          ${this.#command(mod.install)}
        </div>`)}
        ${offer.extras.map((extra) => html`<div class="add" data-add=${`${extra.module}[${extra.extra}]`}>
          <p>${extra.title}</p>
          ${extra.sentence ? html`<p class="more">${extra.sentence}</p>` : nothing}
          ${this.#command(extra.install)}
        </div>`)}` : nothing}
    </div></section>`;
  }

  #command(text: string) {
    if (!text) return nothing;
    return html`<p class="cmd"><code>${text}</code><button type="button" data-action="copy" aria-label=${`Copy ${text}`}
      @click=${() => void this.#copy(text)}>${this.copied === text ? "Copied" : "Copy"}</button></p>`;
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, ModulesPage);
