// The Sessions tab: its reads and its view. The tab's logic is in sessions-tab-model.ts;
// this file opens and closes the reads the model names and draws what it gives.
//
//   div[data-part=sessions-tab]   the tab
//   div[data-part=chips]          `This window N`, `Running now N`, `Last 30 days N` on the
//                                 kit's switch, then the range menu the page draws
//   div[data-part=narrow]         the harness switch, the project (or folder) and model
//                                 selects, and `Find a session`
//   p[data-part=sentence]         what the list holds, and at its right how a row opens
//                                 and what checking does, with `Compare` once two are
//                                 checked
//   table[data-table=sessions-tab] the rows: a check, the name, the project or folder, the
//                                 start, how long it was active, requests, output, context
//                                 and cost with bars, and with cache's records Cache and To
//                                 resume
//
// Reads: `/api/sessions` for the list (since the window opened, or over the range), one
// row each for the two chips' counts, launcher's running launches (which the page reads)
// with `/api/session` for each, and with cache installed, at the desk, cache's
// `/api/clocks` and its topic `clocks`. A read of launcher's or cache's that fails takes
// only its own pieces away.

import { css, html, nothing } from "lit";
import { repeat } from "lit/directives/repeat.js";

import { api, gateway, installed, readLater, subscribe, WaitClock } from "/m/ui/client.js";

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
  checkWords, chipsModel, COMPARE, countPath, findOf, findRunning, heldScope, holdScope, listPath, modelSelect,
  nextTabOrder, placePick, placeSelect, runningReads, runningRow, scopedRange, scopeOf, sentence, sortRows, stepCursor,
  tabTable, toggleChecked,
} from "./sessions-tab-model.ts";
import type { Checked, ChipKey, Scope, Select, TabOrder, TabRow, TabSort, TabTable } from "./sessions-tab-model.ts";

/** How many rows the list reads first, and each `Load more`. */
export const TAB_PAGE = 100;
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

const openedOf = (lead: Window | null | undefined): string | null | undefined =>
  (lead === undefined ? undefined : typeof lead?.opened === "string" ? lead.opened : null);

export class SessionsTab {
  by: TabOrder = { sort: "cost", order: "desc" };
  /** What is typed in `Find a session`, and the find sent once typing paused. */
  typed = "";
  #sent: string | null = null;
  checked: Checked[] = [];
  cursor = 0;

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
      now: this.#clocks?.now() ?? Date.now() / 1000, checked: this.checked,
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
    this.cursor = 0;
    this.#update();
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
      this.cursor = 0;
    }
    this.#update();
  }

  /** The tab's keys: `j` and `k` move the cursor, `x` checks its row, Enter opens it.
   * True for a key the tab took. */
  key(event: KeyboardEvent, facts: TabFacts, acts: TabActs): boolean {
    const target = event.composedPath()[0] as HTMLElement | undefined;
    const rows = this.#table(facts, this.scope(facts)).rows;
    if (event.key === "j" || event.key === "k") {
      this.cursor = stepCursor(this.cursor, event.key, rows.length);
      this.#update();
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
                            state: facts.state, find: this.#sent, by: this.by, home: facts.home });
    const stale = list?.stale === true;
    const waiting = (list?.loading === true || stale) && this.#waited.waitedMs() >= READING_AFTER_MS;
    const harness = line?.harness ?? null;
    return html`<div class="stab" data-part="sessions-tab">
      <div class="chips" data-part="chips">
        <moxi-ui-switch label="Which sessions" value=${chips.value ?? nothing}
          @moxi-switch-change=${(event: CustomEvent<{ value: string }>) => this.#pickChip(event.detail.value, facts.state)}>
          ${chips.chips.map((chip) => html`<moxi-ui-segment value=${chip.key}>${chip.label}</moxi-ui-segment>`)}
        </moxi-ui-switch>
        ${line === null ? nothing : acts.menu(scopedRange(line.range, scope))}
      </div>
      <div class="narrow" data-part="narrow">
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
          type="button" class="act compare" data-act="compare"
          @click=${() => acts.compare(this.checked[0], this.checked[1])}>${COMPARE}</button>` : nothing}</p>
      </div>
      ${table.rows.length === 0
        ? (list?.loading ? html`<p class="none" data-part="reading">${READING_WORDS}</p>`
          : said === null ? nothing : html`<p class="none" data-part="none">${NO_SESSIONS}</p>`)
        : this.#rows(table, acts, stale)}
      ${scope !== "running" && (list?.value?.more ?? 0) > 0 ? html`<div class="more" data-part="more"><span></span><button
        type="button" class="act" data-act="show" @click=${() => { void this.#list?.show(); }}>${MORE_WORDS}</button></div>` : nothing}
    </div>`;
  }

  #select(select: Select, key: string, pick: (key: string) => void) {
    return html`<select data-filter=${key} aria-label=${select.label} @change=${(event: Event) => {
      pick((event.target as HTMLSelectElement).value);
    }}>${select.several === null ? nothing : html`<option value="" disabled selected>${select.several}</option>`}${
      select.choices.map((choice) => html`<option value=${choice.key}
        ?selected=${select.several === null && choice.key === select.value}>${choice.label}</option>`)}</select>`;
  }

  #rows(table: TabTable, acts: TabActs, stale: boolean) {
    const cursor = Math.min(this.cursor, table.rows.length - 1);
    const plain = (event: MouseEvent): boolean => event.button === 0 && !event.metaKey && !event.ctrlKey
      && !event.shiftKey && !event.altKey;
    return html`<div class=${stale ? "scroll tabrows stale" : "scroll tabrows"}><table class="tbl" data-part="table"
      data-table="sessions-tab">
      <thead><tr>${table.columns.map((column) => html`<th class=${column.num ? "n" : ""} data-col=${column.key}
        aria-sort=${column.aria ?? nothing}>${column.sort === null ? column.label : html`<button type="button"
          class="act sort" data-sort=${column.sort} @click=${() => this.#sort(column.sort as TabSort)}>${column.label}${
          column.arrow === null ? nothing : html`<span aria-hidden="true"> ${column.arrow}</span>`}</button>`}</th>`)}</tr></thead>
      <tbody>${repeat(table.rows, (row) => row.key, (row, index) => {
        const session = row.session;
        const go = (event: MouseEvent): void => {
          this.cursor = index;
          if (session === null || !plain(event)) return;
          event.preventDefault();
          acts.open(session);
        };
        return html`<tr data-row=${row.key} data-index=${index} tabindex=${index === cursor ? 0 : -1}
          class=${index === cursor ? "on" : ""} data-opens=${session === null ? nothing : ""} @click=${go}>${
          table.columns.map((column) => html`<td class=${column.num ? "n" : ""} data-col=${column.key}>${this.#cell(column.key, row)}</td>`)}</tr>`;
      })}</tbody>
    </table></div>`;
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
          : html` <span class="badge" data-part="badge" title=${row.badge.title}>${row.badge.text}</span>`}`;
      case "project": return row.place;
      case "started": return row.started;
      case "active": return row.active;
      case "requests": return row.requests;
      case "output": return row.output;
      case "context":
        return row.context === null ? nothing : html`<span class="bar" title=${row.context.title ?? nothing}>${
          row.context.window === null ? nothing : html`<moxi-ui-meter value=${row.context.tokens} max=${row.context.window}
            label=${row.context.title ?? "Context"}></moxi-ui-meter>`}<span>${row.context.words}</span></span>`;
      case "cost":
        return html`<span class="bar"><moxi-ui-meter value=${row.cost.fraction} max="1" tone="faint"
          label="Cost against the dearest row"></moxi-ui-meter><span>${row.cost.words}</span>${row.cost.why === null ? nothing
          : html`<span class="nw" title=${row.cost.why} aria-label=${row.cost.why}>*</span>`}</span>`;
      case "cache": return row.cache ?? nothing;
      case "resume":
        return row.resume === null ? nothing : html`<span title=${row.resume.title ?? nothing}>${row.resume.text}</span>`;
    }
  }
}

/** The tab's own styles, beside the page's. */
export const SESSIONS_TAB_STYLES = css`
  .stab { display: grid; gap: 10px; margin-top: 14px; }
  .stab .chips, .stab .narrow { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 14px; }
  .stab .find { min-width: 180px; flex: 1 1 180px; max-width: 320px; }
  .stab .said { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 4px 18px; font-size: 14px; line-height: 20px; }
  .stab .said p { margin: 0; }
  .stab .said .acts, .stab .dim { color: var(--moxi-text-dim); }
  .stab .act.compare { color: var(--moxi-accent); }
  .stab .scroll.tabrows { max-height: 560px; overflow: auto; }
  .stab .scroll.tabrows.stale { opacity: 0.6; }
  .stab .scroll.tabrows thead th { position: sticky; top: 0; z-index: 1; background: var(--moxi-bg); }
  .stab tbody tr { white-space: nowrap; }
  .stab .filt { margin: 0; }
  .stab tbody tr.on td { background: var(--moxi-bg-raised); }
  .stab tbody tr.on:focus-visible { outline: 1px solid var(--moxi-border-strong); outline-offset: -1px; }
  .stab .chk { margin: 0 8px 0 0; vertical-align: middle; }
  .stab .bar { display: inline-flex; align-items: center; gap: 6px; --moxi-meter-width: 56px; }
  /* On a phone the table drops Started, Active, Requests and Output, and the session's
     name and its project wrap, so a row shows the session and its cost without scrolling. */
  @media (max-width: 720px) {
    .stab [data-col=started], .stab [data-col=active], .stab [data-col=requests], .stab [data-col=output] { display: none; }
    .stab tbody td[data-col=session], .stab tbody td[data-col=project] { white-space: normal; overflow-wrap: anywhere; }
    .stab .bar { --moxi-meter-width: 32px; }
  }
`;
