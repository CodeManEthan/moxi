// The Sessions tab: its reads and its view. The tab's logic is in sessions-tab-model.ts;
// this file opens and closes the reads the model names and draws what it gives.
//
//   div[data-part=sessions-tab]   the tab
//   div[data-part=chips]          the first toolbar row: `This window N`, `Running now N`,
//                                 `Last 30 days N` on the kit's switch, then the range menu
//                                 the page draws, its button drawn as a field
//   div[data-part=narrow]         the second toolbar row: the harness switch, the project (or
//                                 folder) and model selects, and `Find a session`
//   p[data-part=sentence]         what the list holds, and at its right how a row opens
//                                 and what checking does, with `Compare` (a small bordered
//                                 button) once two are checked
//   table[data-table=sessions-tab] the rows, in the kit's table look: a check, the name (a
//                                 Codex session's `codex` chip after it), the project or
//                                 folder, the start, how long it was active, requests,
//                                 output, context (with a tick at each of the session's own
//                                 restart marks and `past 2×` naming the highest passed, in
//                                 the words of a row that needs the person) and cost with
//                                 bars on priced rows, and with cache's records Cache and To
//                                 resume; in a
//                                 box of their own (a `.moxi-box`) that scrolls, only those
//                                 in view drawn; with none, an empty state with the session
//                                 icon
//   div[data-part=more]           `Load more`, a small bordered button under the box, while
//                                 sessions are left to read
//
// The list reads 500 rows at a time: the next page is read as the rows drawn near the end
// of those read, or on `Load more`. A page that failed is read again only on a scroll that
// moves the rows drawn, or on `Load more`. The cursor is one row: `j`, `k` and the arrow
// keys move it, `x` checks its row and Enter opens it.
//
// Reads: `/api/sessions` for the list (since the window opened, or over the range), one
// row each for the two chips' counts, launcher's running launches (which the page reads)
// with `/api/session` for each, and with cache installed, at the desk, cache's
// `/api/clocks` and its topic `clocks`. A read of launcher's or cache's that fails takes
// only its own pieces away.

import { css, html, nothing } from "lit";
import { Directive, directive, PartType } from "lit/directive.js";
import type { ElementPart, PartInfo } from "lit/directive.js";
import { ref } from "lit/directives/ref.js";
import { repeat } from "lit/directives/repeat.js";

import { api, gateway, installed, readLater, subscribe, times, WaitClock } from "/m/ui/client.js";

import { addressPath, sessionAddress } from "./address-model.ts";
import { CLOCKS_PATH, CLOCKS_TOPIC, parseClocks } from "./cache-model.ts";
import type { Clocks } from "./cache-model.ts";
import type { Sum } from "./cost-model.ts";
import { Feed, parseReport } from "./feed.ts";
import type { AgentRow, Report, SessionRow, Window } from "./feed.ts";
import { holdState } from "./filter-model.ts";
import type { FilterLine, Menu, PageState } from "./filter-model.ts";
import type { Launched } from "./launched-model.ts";
import { listSum, SessionList } from "./sessions-model.ts";
import {
  checkWords, chipsModel, COMPARE, countPath, findOf, findRunning, heldScope, holdScope, listPath,
  modelSelect, nextTabOrder, placePick, placeSelect, rowWindow, runningReads, runningRow, scopedRange, scopeOf, sentence,
  sortRows, stepCursor, TAB_PAGE, TAB_ROW, tabTable, toggleChecked,
} from "./sessions-tab-model.ts";
import type { Checked, ChipKey, Scope, Select, TabOrder, TabRow, TabSort, TabTable } from "./sessions-tab-model.ts";

/** How long typing pauses before a find is sent, in ms. */
export const FIND_MS = 200;
/** How long a read is out before `Reading…` shows beside the faded list, in ms. */
export const READING_AFTER_MS = 400;

export const FIND_LABEL = "Find a session";
export const HARNESS_LABEL = "Harness";
export const ALL_HARNESSES = "All";
export const READING_WORDS = "Reading…";
export const NO_SESSIONS = "No session here.";
export const MORE_WORDS = "Load more";

/** What the page knows that the tab reads and draws under. */
export interface TabFacts {
  state: PageState;
  today: string;
  /** The leading window; null with none, undefined before the limits answered. */
  lead: Window | null | undefined;
  /** Launcher's running launches: undefined before its first answer, null without
   * launcher or while its read fails. */
  launched: Launched | null | undefined;
  projects: boolean;
  home: string | null;
}

/** What the tab asks the page to do. */
export interface TabActs {
  open(session: Checked): void;
  compare(a: Checked, b: Checked): void;
  /** The page's own drawing of a filter menu, for the range. */
  menu(menu: Menu): unknown;
}

/** An element's height in px, written to the element's own style. The shell's style
 * policy (style-src 'self') refuses a style attribute in markup, and Lit's styleMap writes
 * one on its first draw; a write to the element's style is allowed. */
class HeightPx extends Directive {
  constructor(info: PartInfo) {
    super(info);
    if (info.type !== PartType.ELEMENT) throw new Error("heightPx goes on an element");
  }

  render(_px: number) {
    return nothing;
  }

  override update(part: ElementPart, [px]: [number]) {
    (part.element as HTMLElement).style.height = `${px}px`;
    return nothing;
  }
}

const heightPx = directive(HeightPx);

const openedOf = (lead: Window | null | undefined): string | null | undefined =>
  (lead === undefined ? undefined : typeof lead?.opened === "string" ? lead.opened : null);

export class SessionsTab {
  by: TabOrder = { sort: "cost", order: "desc" };
  /** What is typed in `Find a session`, and the find sent once typing paused. */
  typed = "";
  #sent: string | null = null;
  checked: Checked[] = [];
  cursor = 0;

  /** The rows' box, how far it is scrolled and how tall it shows, and the height of a
   * drawn row as last measured, at the box's width then. */
  #box: HTMLElement | null = null;
  #top = 0;
  #viewport: number = TAB_ROW.box;
  #rowHeight: number = TAB_ROW.height;
  #measuredAt = -1;
  /** The cursor's row is to be scrolled into view and focused once drawn; how many draws
   * that has waited. */
  #reveal = 0;

  #update: () => void;
  #list: SessionList | null = null;
  #listKey: string | null = null;
  #counts = new Map<ChipKey, { path: string; feed: Feed<Report<SessionRow>> }>();
  #running = new Map<string, Feed<Report<AgentRow>>>();
  #clocks: Feed<Clocks> | null = null;
  #stopClocks: (() => void) | null = null;
  #cancelFind = (): void => {};
  #waited = new WaitClock(READING_AFTER_MS);
  #open = false;

  constructor(update: () => void) {
    this.#update = update;
  }

  /** The scope the tab lists now. */
  scope(facts: TabFacts): Scope {
    return scopeOf(heldScope(), facts.state.range, openedOf(facts.lead), facts.launched);
  }

  /** The list's feed, for the page's failure lines; null while running or closed. */
  get feed(): Feed<unknown> | null {
    return this.#list?.feed ?? null;
  }

  /** The whole sum of the sessions the list holds, for the foot line that says it is not
   * whole; null while running or closed. */
  listed(): Sum | null {
    return listSum(this.#list?.feed.value ?? null);
  }

  /** The rows the tab has read, for naming the page's session tabs. */
  rows(): SessionRow[] {
    return [...(this.#list?.feed.value?.rows ?? []), ...this.#runningRows(null)];
  }

  /** Opens, keeps or closes the tab's reads for what it shows now. */
  follow(facts: TabFacts): void {
    if (!this.#open) this.#start();
    const { state, today } = facts;
    const scope = this.scope(facts);
    const opened = openedOf(facts.lead);
    const find = this.#sent;
    // The list: since the window opened, or over the range. A chip whose read is not in yet
    // waits for it.
    if (scope === "running" || (scope === "window" && typeof opened !== "string")) {
      this.#closeList();
    } else {
      const since = scope === "window" ? opened as string : null;
      const path = (top: number, skip: number): string => listPath(state, today, since, this.by, find, top, skip);
      const key = path(TAB_PAGE, 0);
      if (key !== this.#listKey) {
        const held = this.#list?.feed.value ?? null;
        this.#list?.close();
        this.#listKey = key;
        this.#list = new SessionList((asked: string) => api("usage", asked), path, TAB_PAGE, this.#update, TAB_PAGE);
        this.#list.feed.hold(held);
        this.#waited.stop();
        this.#waited.start(this.#update);
        void this.#list.refresh();
      }
    }
    // The chips' counts, under the filters but not the find.
    for (const chip of ["window", "30d"] as const) {
      const path = countPath(state, today, chip, typeof opened === "string" ? opened : null);
      const kept = this.#counts.get(chip);
      if (kept?.path === path) continue;
      kept?.feed.close();
      if (path === null) {
        this.#counts.delete(chip);
        continue;
      }
      const feed = new Feed<Report<SessionRow>>(() => api("usage", path), parseReport, this.#update).hold(kept?.feed.value ?? null);
      this.#counts.set(chip, { path, feed });
      void feed.refresh();
    }
    // Each running launch's session, whether or not Running shows, for its chip's count.
    const reads = facts.launched ? runningReads(facts.launched, state, today) : [];
    const wanted = new Set(reads.map((read) => read.path));
    for (const [path, feed] of this.#running) {
      if (!wanted.has(path)) {
        feed.close();
        this.#running.delete(path);
      }
    }
    for (const read of reads) {
      if (this.#running.has(read.path)) continue;
      const feed = new Feed<Report<AgentRow>>(() => api("usage", read.path), parseReport, this.#update);
      this.#running.set(read.path, feed);
      void feed.refresh();
    }
    this.#facts = facts;
  }

  #facts: TabFacts | null = null;

  #start(): void {
    this.#open = true;
    if (installed("cache") && !gateway()) {
      const clocks = new Feed<Clocks>(() => api("cache", CLOCKS_PATH), parseClocks, this.#update);
      this.#clocks = clocks;
      void clocks.refresh().then(() => {
        if (this.#clocks === clocks) this.#stopClocks = subscribe("cache", CLOCKS_TOPIC, (data) => clocks.topic(data));
      });
    }
  }

  #closeList(): void {
    this.#list?.close();
    this.#list = null;
    this.#listKey = null;
  }

  /** Closes every read, as the tab is left. */
  close(): void {
    this.#closeList();
    for (const { feed } of this.#counts.values()) feed.close();
    this.#counts.clear();
    for (const feed of this.#running.values()) feed.close();
    this.#running.clear();
    this.#clocks?.close();
    this.#clocks = null;
    this.#stopClocks?.();
    this.#stopClocks = null;
    this.#cancelFind();
    this.#waited.stop();
    this.#open = false;
  }

  /** Reads everything again, as after a pass. */
  refresh(): void {
    void this.#list?.refresh();
    for (const { feed } of this.#counts.values()) void feed.refresh();
    for (const feed of this.#running.values()) void feed.refresh();
  }

  #runningRows(find: string | null): SessionRow[] {
    const launched = this.#facts?.launched ?? null;
    const rows: SessionRow[] = [];
    for (const feed of this.#running.values()) {
      const report = feed.value;
      const ref = report?.ref ?? null;
      const launch = launched === null || ref === null || ref.session_id === null ? null
        : launched.get(`${ref.harness}/${ref.session_id}`) ?? null;
      const row = runningRow(report, launch);
      if (row !== null) rows.push(row);
    }
    return findRunning(rows, find);
  }

  /** The rows shown now, in the tab's order. */
  #shown(facts: TabFacts, scope: Scope): SessionRow[] {
    if (scope === "running") return sortRows(this.#runningRows(this.#sent), this.by, facts.projects);
    return this.#list?.feed.value?.rows ?? [];
  }

  #table(facts: TabFacts, scope: Scope): TabTable {
    return tabTable({
      rows: this.#shown(facts, scope), by: this.by, today: facts.today, projects: facts.projects, home: facts.home,
      running: scope === "running", launched: facts.launched ?? null, clocks: this.#clockValue(),
      now: this.#clocks?.now() ?? Date.now() / 1000, checked: this.checked, clock: times,
    });
  }

  #clockValue(): Clocks | null {
    const feed = this.#clocks;
    if (feed === null || feed.failure !== null || feed.refused !== null || feed.gone) return null;
    return feed.value;
  }

  #typed(text: string): void {
    this.typed = text;
    this.#cancelFind();
    this.#cancelFind = readLater(() => {
      this.#sent = findOf(text);
      this.#update();
    }, FIND_MS);
  }

  #sort(sort: TabSort): void {
    this.by = nextTabOrder(this.by, sort);
    this.#toTop();
    this.#update();
  }

  /** The cursor on the first row, and the box scrolled to it. */
  #toTop(): void {
    this.cursor = 0;
    this.#top = 0;
    if (this.#box !== null) this.#box.scrollTop = 0;
  }

  #check(one: Checked): void {
    this.checked = toggleChecked(this.checked, one);
    this.#update();
  }

  #pickChip(key: string, state: PageState): void {
    if (key === "30d") {
      holdScope(null, state.range);
      holdState({ range: { kind: "30d" } });
    } else {
      holdScope(key as Scope, state.range);
      this.#toTop();
    }
    this.#update();
  }

  /** The tab's keys: `j` and `k` move the cursor, `x` checks its row, Enter opens it.
   * True for a key the tab took. The arrow keys move it too, from a row of the table. */
  key(event: KeyboardEvent, facts: TabFacts, acts: TabActs): boolean {
    const target = event.composedPath()[0] as HTMLElement | undefined;
    const rows = this.#table(facts, this.scope(facts)).rows;
    if (event.key === "j" || event.key === "k") {
      this.#step(event.key, rows.length);
      return true;
    }
    const row = rows[Math.min(this.cursor, rows.length - 1)];
    if (row?.session == null) return false;
    if (event.key === "x") {
      this.#check(row.session);
      return true;
    }
    if (event.key === "Enter" && (target === undefined || target.tagName === "BODY" || target.tagName === "TR"
                                  || target.tagName.startsWith("MOXI-"))) {
      acts.open(row.session);
      return true;
    }
    return false;
  }

  /** Holds the rows' box as it is drawn. A new box (the table drawn again after none) starts
   * at its own scroll, not the one held from the last. */
  #held = (box?: Element): void => {
    const now = (box as HTMLElement | undefined) ?? null;
    if (now === this.#box) return;
    this.#box = now;
    if (now !== null && now.scrollTop !== this.#top) {
      this.#top = now.scrollTop;
      this.#update();
    }
  };

  /** Moves the cursor a row for `key`, and brings its row into view with the focus. */
  #step(key: string, count: number): void {
    this.cursor = stepCursor(Math.min(this.cursor, Math.max(0, count - 1)), key, count);
    this.#reveal = 1;
    this.#update();
  }

  /** After a draw: the box's height and a drawn row's, measured again when the box's width
   * changed; and the cursor's row, if it is to be revealed, scrolled into view and focused.
   * A row not drawn yet is scrolled to first and revealed on the next draw. */
  #afterDraw(count: number): void {
    const box = this.#box;
    if (box === null || !box.isConnected) return;
    let again = false;
    const viewport = box.clientHeight;
    if (viewport > 0 && Math.abs(viewport - this.#viewport) > 0.5) {
      this.#viewport = viewport;
      again = true;
    }
    if (box.clientWidth !== this.#measuredAt) {
      const drawn = [...box.querySelectorAll<HTMLElement>("tbody tr[data-index]")];
      const tall = drawn.reduce((sum, row) => sum + row.offsetHeight, 0) / (drawn.length || 1);
      if (drawn.length > 0 && tall > 0) {
        this.#measuredAt = box.clientWidth;
        if (Math.abs(tall - this.#rowHeight) > 0.5) {
          this.#rowHeight = tall;
          again = true;
        }
      }
    }
    if (this.#reveal > 0 && count > 0) {
      const at = Math.min(this.cursor, count - 1);
      const row = box.querySelector<HTMLElement>(`tbody tr[data-index="${at}"]`);
      if (row !== null) {
        this.#reveal = 0;
        row.scrollIntoView({ block: "nearest" });
        row.focus({ preventScroll: true });
      } else if (this.#reveal < 4) {
        this.#reveal += 1;
        box.scrollTop = Math.max(0, at * this.#rowHeight - this.#viewport / 2);
        this.#top = box.scrollTop;
        again = true;
      } else {
        this.#reveal = 0;
      }
    }
    if (again) this.#update();
  }

  // --- the view -----------------------------------------------------------------------------

  render(facts: TabFacts, line: FilterLine | null, acts: TabActs) {
    const scope = this.scope(facts);
    const opened = openedOf(facts.lead);
    const table = this.#table(facts, scope);
    const list = this.#list?.feed ?? null;
    const runningCount = facts.launched ? this.#runningRows(null).length : null;
    const counts: Partial<Record<ChipKey, number | null>> = {
      window: this.#counts.get("window")?.feed.value?.count ?? null,
      "30d": this.#counts.get("30d")?.feed.value?.count ?? null,
      running: runningCount,
    };
    const chips = chipsModel({ scope, range: facts.state.range, opened, running: facts.launched, counts });
    const count = scope === "running" ? table.rows.length : list?.value?.count ?? null;
    const said = sentence({ scope, count, lead: facts.lead ?? null, opened, range: facts.state.range, today: facts.today,
                            state: facts.state, find: this.#sent, by: this.by, home: facts.home, clock: times });
    const stale = list?.stale === true;
    const waiting = (list?.loading === true || stale) && this.#waited.waitedMs() >= READING_AFTER_MS;
    const harness = line?.harness ?? null;
    return html`<div class="stab" data-part="sessions-tab">
      <div class="moxi-toolbar chips" data-part="chips">
        <moxi-ui-switch label="Which sessions" value=${chips.value ?? nothing}
          @moxi-switch-change=${(event: CustomEvent<{ value: string }>) => this.#pickChip(event.detail.value, facts.state)}>
          ${chips.chips.map((chip) => html`<moxi-ui-segment value=${chip.key}>${chip.label}</moxi-ui-segment>`)}
        </moxi-ui-switch>
        ${line === null ? nothing : acts.menu(scopedRange(line.range, scope))}
      </div>
      <div class="moxi-toolbar narrow" data-part="narrow">
        ${harness === null ? nothing : html`<moxi-ui-switch label=${HARNESS_LABEL} value=${facts.state.harness || "all"}
          @moxi-switch-change=${(event: CustomEvent<{ value: string }>) => {
            holdState({ harness: event.detail.value === "all" ? "" : event.detail.value });
          }}>${harness.items.map((item) => html`<moxi-ui-segment value=${item.key || "all"}>${
            item.key === "" ? ALL_HARNESSES : item.label}</moxi-ui-segment>`)}</moxi-ui-switch>`}
        ${line?.place ? this.#select(placeSelect(line.place), "place",
                                     (key) => holdState(placePick(facts.state, line.place as Menu, key))) : nothing}
        ${line?.model ? this.#select(modelSelect(line.model), "model", (key) => holdState({ model: key })) : nothing}
        <input type="search" class="find" data-part="find" aria-label=${FIND_LABEL} placeholder=${FIND_LABEL}
          maxlength="200" .value=${this.typed} @input=${(event: Event) => this.#typed((event.target as HTMLInputElement).value)}>
      </div>
      <div class="said">
        <p data-part="sentence">${said ?? nothing}${waiting ? html` <span class="dim" data-part="reading">${READING_WORDS}</span>` : nothing}</p>
        <p class="acts" data-part="check">${checkWords(this.checked.length)}${this.checked.length === 2 ? html` <button
          type="button" class="moxi-button moxi-small" data-act="compare"
          @click=${() => acts.compare(this.checked[0], this.checked[1])}>${COMPARE}</button>` : nothing}</p>
      </div>
      ${table.rows.length === 0
        ? (list?.loading ? html`<p class="none" data-part="reading">${READING_WORDS}</p>`
          : said === null ? nothing : html`<moxi-ui-empty data-part="none" icon="session" line=${NO_SESSIONS}></moxi-ui-empty>`)
        : this.#rows(table, acts, stale, scope !== "running" && (list?.value?.more ?? 0) > 0)}
      ${scope !== "running" && (list?.value?.more ?? 0) > 0 ? html`<div class="more" data-part="more"><span></span><button
        type="button" class="moxi-button moxi-small" data-act="show" @click=${() => { void this.#list?.show(); }}>${MORE_WORDS}</button></div>` : nothing}
    </div>`;
  }

  #select(select: Select, key: string, pick: (key: string) => void) {
    return html`<select data-filter=${key} aria-label=${select.label} @change=${(event: Event) => {
      pick((event.target as HTMLSelectElement).value);
    }}>${select.several === null ? nothing : html`<option value="" disabled selected>${select.several}</option>`}${
      select.choices.map((choice) => html`<option value=${choice.key}
        ?selected=${select.several === null && choice.key === select.value}>${choice.label}</option>`)}</select>`;
  }

  /** The table in its box, which scrolls inside the kit's box. Only the rows in view are drawn, with the space of those above
   * and below kept; as the rows drawn near the end of those read and `more` are left, the
   * next page is read. */
  #rows(table: TabTable, acts: TabActs, stale: boolean, more: boolean) {
    const count = table.rows.length;
    const cursor = Math.min(this.cursor, count - 1);
    const plain = (event: MouseEvent): boolean => event.button === 0 && !event.metaKey && !event.ctrlKey
      && !event.shiftKey && !event.altKey;
    const win = rowWindow(count, this.#top, this.#viewport, this.#rowHeight);
    if (win.near && more) queueMicrotask(() => { void this.#list?.showNear(); });
    queueMicrotask(() => this.#afterDraw(count));
    const scrolled = (event: Event): void => {
      const box = event.currentTarget as HTMLElement;
      this.#top = box.scrollTop;
      if (box.clientHeight > 0) this.#viewport = box.clientHeight;
      const moved = rowWindow(count, this.#top, this.#viewport, this.#rowHeight);
      if (moved.start === win.start && moved.end === win.end) return;
      if (more && moved.near) void this.#list?.show();
      this.#update();
    };
    const keyed = (event: KeyboardEvent): void => {
      if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
      if (event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
      event.preventDefault();
      this.#step(event.key, count);
    };
    const pad = (px: number) => (px > 0 ? html`<tr class="pad" aria-hidden="true" ${heightPx(px)}></tr>` : nothing);
    return html`<div class="moxi-box tabbox"><div class=${stale ? "scroll tabrows stale" : "scroll tabrows"} data-part="rows"
      ${ref(this.#held)} @scroll=${scrolled}><table class="moxi-table" data-part="table" data-table="sessions-tab"
      aria-rowcount=${count + 1}>
      <thead><tr>${table.columns.map((column) => html`<th class=${column.num ? "moxi-num" : ""} data-col=${column.key}
        aria-sort=${column.aria ?? nothing}>${column.sort === null ? column.label : html`<button type="button"
          class="act sort" data-sort=${column.sort} @click=${() => this.#sort(column.sort as TabSort)}>${column.label}${
          column.arrow === null ? nothing : html`<span aria-hidden="true"> ${column.arrow}</span>`}</button>`}</th>`)}</tr></thead>
      <tbody @keydown=${keyed}>${pad(win.above)}${repeat(table.rows.slice(win.start, win.end), (row) => row.key, (row, at) => {
        const index = win.start + at;
        const session = row.session;
        const go = (event: MouseEvent): void => {
          this.cursor = index;
          if (session === null || !plain(event)) return;
          event.preventDefault();
          acts.open(session);
        };
        return html`<tr data-row=${row.key} data-index=${index} aria-rowindex=${index + 2} tabindex=${index === cursor ? 0 : -1}
          class=${index === cursor ? "on" : ""} data-opens=${session === null ? nothing : ""} @click=${go}>${
          table.columns.map((column) => html`<td class=${column.num ? "moxi-num" : ""} data-col=${column.key}>${this.#cell(column.key, row)}</td>`)}</tr>`;
      })}${pad(win.below)}</tbody>
    </table></div></div>`;
  }

  #cell(key: TabTable["columns"][number]["key"], row: TabRow) {
    const session = row.session;
    switch (key) {
      case "session":
        return html`${session === null ? nothing : html`<input type="checkbox" class="chk" aria-label=${`Check ${row.name}`}
          .checked=${row.checked} @click=${(event: Event) => event.stopPropagation()}
          @change=${() => this.#check(session)}>`}${session === null ? row.name : html`<a class="go"
          href=${addressPath(sessionAddress(session.harness, session.session))}
          @click=${(event: MouseEvent) => { if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey) event.stopPropagation(); }}>${
          row.name}</a>`}${row.badge === null ? nothing
          : html` <span class="moxi-chip" data-part="badge" title=${row.badge.title}>${row.badge.text}</span>`}`;
      case "project": return row.place;
      case "started": return row.started;
      case "active": return row.active;
      case "requests": return row.requests;
      case "output": return row.output;
      case "context":
        return row.context === null ? nothing : html`<span class="bar" title=${row.context.title ?? nothing}>${
          row.context.window === null ? nothing : html`<moxi-ui-meter value=${row.context.tokens} max=${row.context.window}
            tick=${row.context.ticks ?? nothing} label=${row.context.title ?? "Context"}></moxi-ui-meter>`}<span>${row.context.words}</span>${
          row.context.past === null ? nothing : html`<span class=${row.context.warn ? "past moxi-need" : "past"}
            data-part="past">${row.context.past}</span>`}</span>`;
      case "cost":
        return html`<span class="bar">${row.cost.fraction === null ? nothing : html`<moxi-ui-meter value=${row.cost.fraction} max="1" tone="faint"
          label="Cost against the dearest row"></moxi-ui-meter>`}<span>${row.cost.words}</span>${row.cost.why === null ? nothing
          : html`<span class="nw" title=${row.cost.why} aria-label=${row.cost.why}>*</span>`}</span>`;
      case "cache": return row.cache ?? nothing;
      case "resume":
        return row.resume === null ? nothing : html`<span title=${row.resume.title ?? nothing}>${row.resume.text}</span>`;
    }
  }
}

/** The tab's own styles, beside the page's. What the kit does not draw is drawn here, in
 * the theme's tokens: the fields' height, the range menu's button as a field, the sort
 * buttons in their column's label, the box that scrolls in the kit's box, its sticky
 * header and the cursor's row. */
export const SESSIONS_TAB_STYLES = css`
  .stab { display: grid; gap: 10px; margin-top: 14px; }
  .stab .moxi-toolbar { gap: 8px 14px; margin: 0; }
  .stab .find { min-width: 180px; flex: 1 1 180px; max-width: 320px; }
  .stab select { box-sizing: border-box; height: 36px; max-width: 100%; padding: 0 8px;
                 border: 1px solid var(--moxi-border-strong); border-radius: var(--moxi-radius);
                 background-color: var(--moxi-bg-raised); color: var(--moxi-text); font: inherit; }
  .stab .filt { margin: 0; align-items: center; }
  .stab .filt .f { display: inline-flex; align-items: center; min-width: 0; }
  .stab .filt button.pick { display: inline-flex; align-items: center; box-sizing: border-box; height: 36px;
                            padding: 0 12px; border: 1px solid var(--moxi-border-strong); border-radius: var(--moxi-radius);
                            background: var(--moxi-bg-raised); color: var(--moxi-text); }
  .stab .filt button.pick:hover { background: var(--moxi-bg-hover); }
  .stab .said { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 4px 18px;
                min-height: 26px; font-size: 14px; line-height: 20px; }
  .stab .said p { margin: 0; }
  .stab .said .acts, .stab .dim { color: var(--moxi-text-dim); }
  .stab .said .acts .moxi-button { margin-left: 6px; }
  /* The rows scroll in a box of their own inside the kit's box, inside its round corners. */
  .stab .scroll.tabrows { max-height: ${TAB_ROW.box}px; overflow: auto; padding: 0; scroll-padding-top: 34px;
                          border-radius: calc(var(--moxi-radius-lg) - 1px); }
  .stab .scroll.tabrows.stale { opacity: 0.6; }
  .stab .scroll.tabrows thead th { position: sticky; top: 0; z-index: 1; background: var(--moxi-bg-sunken); }
  .stab .moxi-table { font-size: var(--moxi-font-size-sm); }
  /* Narrower cells than the kit's, so at 1280 px every column holds one line unscrolled. */
  .stab .moxi-table :is(th, td) { padding-left: 5px; padding-right: 5px; }
  .stab .moxi-table :is(th, td):first-child { padding-left: 12px; }
  .stab .moxi-table :is(th, td):last-child { padding-right: 12px; }
  .stab .moxi-table th button.sort { color: inherit; text-transform: inherit; letter-spacing: inherit; }
  .stab .moxi-table th:is([aria-sort=ascending], [aria-sort=descending]) { color: var(--moxi-text); }
  .stab .moxi-table tr[data-opens] { cursor: pointer; }
  .stab .moxi-table td a.go { color: var(--moxi-text); text-decoration: none; }
  .stab .moxi-table tr[data-opens]:hover a.go, .stab .moxi-table td a.go:focus-visible { text-decoration: underline; }
  .stab tbody tr { white-space: nowrap; }
  .stab tbody tr.on td { background: var(--moxi-bg-sunken); }
  .stab tbody tr.on:focus-visible { outline: 1px solid var(--moxi-border-strong); outline-offset: -1px; }
  .stab .chk { margin: 0 8px 0 0; vertical-align: middle; }
  .stab .moxi-chip { vertical-align: middle; }
  .stab .bar { display: inline-flex; align-items: center; gap: 6px; --moxi-meter-width: 32px; }
  .stab .past:not(.moxi-need) { color: var(--moxi-text-dim); }
  .stab .more { margin-top: 0; padding: 0; border-top: 0; }
  /* On a phone the table drops Started, Active, Requests, Output and To resume, and the
     session's name and its project wrap, so a row shows the session and its cost without
     scrolling; its cells keep 6 px at each side. */
  @media (max-width: 720px) {
    .stab [data-col=started], .stab [data-col=active], .stab [data-col=requests], .stab [data-col=output],
      .stab [data-col=resume] { display: none; }
    .stab tbody td[data-col=session], .stab tbody td[data-col=project] { white-space: normal; overflow-wrap: anywhere; }
    .stab .moxi-table :is(th, td) { padding-left: 6px; padding-right: 6px; }
  }
`;
