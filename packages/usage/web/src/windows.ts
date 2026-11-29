// The Windows tab as the page draws it: its reads, held while the tab shows, and thin Lit
// templates over windows-model's figures. The period picked and the measure are held for
// the document's life, so the tab opens again as it was left.

import { css, html, nothing, svg } from "lit";
import type { TemplateResult } from "lit";
import type { ApiResult } from "/m/ui/client.js";

import { CHART, TABLE } from "./chart-model.ts";
import type { Table } from "./chart-model.ts";
import { START, heatPath } from "./filter-model.ts";
import { Feed, parsePeriods, parseReport, parseWindow } from "./feed.ts";
import type { DayRow, ModelRow, OpenedWindow, Periods, Report, SessionRef, SessionRow, Window } from "./feed.ts";
import type { Cost } from "./frame-model.ts";
import { windowPath } from "./window-model.ts";
import {
  BARS_SIZE, barsDraw, CALENDAR_LABEL, calendarModel, inspectorModel, MEASURES, periodModelsPath, periodSessionsPath,
  periodsPath, pickedPeriod, windowBars, windowsHeading,
} from "./windows-model.ts";
import type { Calendar, Inspector, WindowBars, WindowsMeasure } from "./windows-model.ts";

// --- held for the document's life ---------------------------------------------------------

/** The picked period's `opened`; null is the open one. */
let picked: string | null = null;
let measure: WindowsMeasure = "cost";
let barsTabled = false;
let calendarTabled = false;

/** The period picked, as the reads and the view take it. */
export function windowsPicked(): string | null {
  return picked;
}

// --- the reads ------------------------------------------------------------------------------

type Read = (path: string) => Promise<ApiResult>;

/**
 * The tab's reads: the window's periods, the unfiltered 53 weeks by day (the calendar's
 * days too), and for the picked period its models and its dearest sessions (the open
 * period's from `/api/window`, a closed one's from `/api/sessions`). Each is made anew
 * when its path changes, the periods and the open period's sessions again when the
 * window's reading changes, and all of them again on `refresh()`.
 */
export class WindowsReads {
  periods: Feed<Periods> | null = null;
  heat: Feed<Report<DayRow>> | null = null;
  models: Feed<Report<ModelRow>> | null = null;
  used: Feed<OpenedWindow> | null = null;
  sessions: Feed<Report<SessionRow>> | null = null;
  #read: Read;
  #onChange: () => void;
  #paths = new Map<string, string | null>();
  #reading: string | null = null;

  constructor(read: Read, onChange: () => void) {
    this.#read = read;
    this.#onChange = onChange;
  }

  #made<V>(name: string, feed: Feed<V> | null, path: string | null, parse: (data: unknown) => V | null): Feed<V> | null {
    if ((this.#paths.get(name) ?? null) === path && (feed !== null || path === null)) return feed;
    this.#paths.set(name, path);
    feed?.close();
    if (path === null) return null;
    const made = new Feed<V>(() => this.#read(path), parse, this.#onChange);
    void made.refresh();
    return made;
  }

  /** Follows the window (null when the tab has none) and the picked period. */
  follow(row: Window | null, today: string): void {
    this.heat = this.#made("heat", this.heat, heatPath(START, today), parseReport<DayRow>);
    const reading = row === null ? null : `${row.observed_at ?? ""} ${row.used_percent ?? ""}`;
    const before = this.periods;
    this.periods = this.#made("periods", this.periods, row === null ? null : periodsPath(row), parsePeriods);
    const again = before !== null && before === this.periods && reading !== this.#reading;
    this.#reading = reading;
    if (again) void this.periods?.refresh();
    const answer = this.periods?.value ?? null;
    const period = pickedPeriod(answer, picked);
    this.models = this.#made("models", this.models, period === null ? null : periodModelsPath(period),
                             parseReport<ModelRow>);
    const usedPath = period === null || !period.open || row === null || row.window_minutes === null ? null
      : windowPath({ harness: row.harness, limit: row.limit_id, minutes: row.window_minutes });
    const usedBefore = this.used;
    this.used = this.#made("used", this.used, usedPath, parseWindow);
    if (again && usedBefore !== null && usedBefore === this.used) void this.used?.refresh();
    this.sessions = this.#made("sessions", this.sessions,
                               period === null || period.open || answer === null ? null
                                 : periodSessionsPath(period, answer.harness), parseReport<SessionRow>);
  }

  #all(): (Feed<unknown> | null)[] {
    return [this.periods, this.heat, this.models, this.used, this.sessions];
  }

  refresh(): void {
    for (const feed of this.#all()) void feed?.refresh();
  }

  close(): void {
    for (const feed of this.#all()) feed?.close();
    this.periods = this.heat = this.models = this.used = this.sessions = null;
    this.#paths.clear();
  }

  /** Each read with what the page calls it, for the lines that say a read failed. */
  named(): { what: string; read: Feed<unknown> }[] {
    const out: { what: string; read: Feed<unknown> }[] = [];
    const add = (what: string, read: Feed<unknown> | null): void => {
      if (read !== null) out.push({ what, read });
    };
    add("The weekly windows", this.periods);
    add("The 53 weeks by day", this.heat);
    add("The window's models", this.models);
    add("The window's sessions", this.used);
    add("The window's sessions", this.sessions);
    return out;
  }

  /** Whether a read is out over a value it shows. */
  get stale(): boolean {
    return this.#all().some((feed) => feed?.stale === true);
  }
}

/** A feed's value while its last read was good. */
function good<V>(feed: Feed<V> | null): V | null {
  if (feed === null || feed.loading || feed.failure !== null || feed.refused !== null || feed.gone) return null;
  return feed.value;
}

// --- the view -------------------------------------------------------------------------------

export interface WindowsActs {
  /** Draws the page again after a pick or a switch. */
  update(): void;
  /** Opens a session's tab. */
  openSession(harness: string, id: string, event: MouseEvent): void;
  /** A session's address, for its link. */
  sessionHref(harness: string, id: string): string;
  /** A session's name and where, as the page names one. */
  name(ref: SessionRef): { name: string; where: string | null };
}

export interface WindowsFacts {
  reads: WindowsReads;
  row: Window | null;
  today: string;
  cost: Cost | null;
  /** The 53-week map, drawn by the page. */
  map: TemplateResult | typeof nothing;
}

function pick(opened: string, acts: WindowsActs): void {
  picked = opened;
  acts.update();
}

function pickKey(event: KeyboardEvent, opened: string, acts: WindowsActs): void {
  if (event.key !== "Enter" && event.key !== " ") return;
  event.preventDefault();
  pick(opened, acts);
}

function table(model: Table) {
  return html`<div class="scroll"><table class="tbl" data-part="table">
    <thead><tr>${model.columns.map((column) => html`<th class=${column.num ? "n" : ""}>${column.label}</th>`)}</tr></thead>
    <tbody>${model.rows.map((row) => html`<tr data-row=${row.key}>${row.cells.map((cell, i) =>
      html`<td class=${model.columns[i]?.num ? "n" : ""}>${cell}</td>`)}</tr>`)}</tbody>
  </table></div>`;
}

function bars(model: WindowBars, acts: WindowsActs) {
  const draw = barsDraw(model);
  const size = BARS_SIZE;
  return html`<div class="scroll from-end"><svg class="ch wbars" data-part="bars" role="group" aria-label="Each window's ${
    model.measure === "cost" ? "cost" : "output tokens"}, oldest first" width=${draw.width} height=${draw.height}
    viewBox="0 0 ${draw.width} ${draw.height}">${svg`
    ${draw.bars.map((bar) => svg`<g class=${bar.picked ? "wb picked" : "wb"} data-opened=${bar.opened} tabindex="0"
        role="button" aria-pressed=${String(bar.picked)} aria-label=${bar.aria} @click=${() => pick(bar.opened, acts)}
        @keydown=${(event: KeyboardEvent) => pickKey(event, bar.opened, acts)}>
      <rect class="hit" x=${bar.x - (size.pitch - size.bar) / 2} y="0" width=${size.pitch} height=${draw.height}></rect>
      ${bar.rects.map((part) => svg`<rect class="seg s${part.shade}${bar.picked ? " now" : ""}" data-key=${part.key}
          x=${bar.x} y=${part.y} width=${size.bar} height=${part.height} rx="1"></rect>`)}
      <text class=${bar.picked ? "v" : ""} x=${bar.middle} y=${bar.y - 4} text-anchor="middle">${bar.label}</text>
      ${bar.percent === null ? nothing : svg`<text class="pc" x=${bar.middle} y=${bar.y - 17}
          text-anchor="middle">${bar.percent}</text>`}
      <text x=${bar.middle} y=${draw.base + 14} text-anchor="middle">${bar.under[0]}</text>
      <text x=${bar.middle} y=${draw.base + 28} text-anchor="middle">${bar.under[1]}</text></g>`)}
    ${draw.usual === null ? nothing : svg`<line class="usual" x1="0" x2=${draw.width} y1=${draw.usual.y}
        y2=${draw.usual.y}></line><text class="usual" x=${draw.width} y=${draw.usual.y - 4}
        text-anchor="end">${draw.usual.label}</text>`}`}</svg></div>`;
}

function legend(model: WindowBars) {
  return html`<ul class="legend" data-part="legend">${model.series.map((item) => html`<li data-key=${item.key}>
    <svg width="9" height="9" aria-hidden="true"><rect class="seg s${item.shade} now" width="9" height="9"
      rx="1"></rect></svg>${item.label}</li>`)}</ul>`;
}

function calendar(model: Calendar, acts: WindowsActs) {
  const pitch = 16;
  const cell = 13;
  const left = 30;
  const top = 16;
  const width = left + model.columns.length * pitch;
  const height = top + model.rows.length * pitch;
  return html`<div class="scroll"><svg class="ch hm wcal" data-part="calendar" role="group"
    aria-label="Each day's estimated cost, a column a window" width=${width} height=${height}
    viewBox="0 0 ${width} ${height}">${svg`
    ${model.rows.map((label, i) => svg`<text x="0" y=${top + i * pitch + cell / 2} dominant-baseline="middle">${label}</text>`)}
    ${model.columns.map((column, k) => svg`<g class=${column.picked ? "col picked" : "col"} data-opened=${column.opened}>
      ${column.picked ? svg`<rect class="pk" x=${left + k * pitch - 1.5} y=${top - 1.5} width=${cell + 3}
          height=${model.rows.length * pitch - pitch + cell + 3} rx="3"></rect>` : nothing}
      ${column.cells.map((one, i) => one === null ? nothing : svg`<rect class="hc h${one.step}" data-day=${one.day}
          x=${left + k * pitch} y=${top + i * pitch} width=${cell} height=${cell} rx="2" tabindex="0" role="button"
          aria-label=${one.aria} @click=${() => pick(column.opened, acts)}
          @keydown=${(event: KeyboardEvent) => pickKey(event, column.opened, acts)}><title>${one.aria}</title></rect>`)}
    </g>`)}`}</svg></div>`;
}

function inspector(model: Inspector, cost: Cost | null, acts: WindowsActs) {
  return html`<aside class="winsp" data-part="inspector" aria-label=${model.title}>
    <h3>${model.title}</h3>
    <p class="dim" data-part="period-status">${model.status}</p>
    <dl>${model.lines.map((line) => html`<div data-line=${line.key}><dt>${line.label}</dt><dd>${line.figure}</dd></div>`)}</dl>
    ${cost === null ? nothing : html`<dl class="costs" data-part="cost">${cost.rows.map((row) => html`<div
        data-cost=${row.key}><dt>${row.label}</dt><dd title=${row.why ?? nothing}>${row.figure}</dd></div>`)}</dl>`}
    <h4>By model</h4>
    ${model.models === null ? html`<p class="dim">Reading…</p>` : model.models.length === 0
      ? html`<p class="dim">No model was used.</p>`
      : html`<dl data-part="models">${model.models.map((line) => html`<div><dt>${line.label}</dt><dd>${line.figure}</dd></div>`)}</dl>`}
    <h4>Dearest sessions</h4>
    ${model.sessions === null ? html`<p class="dim">Reading…</p>` : html`<ul data-part="sessions">${model.sessions.map((one) =>
      html`<li><a href=${acts.sessionHref(one.harness, one.id)} @click=${(event: MouseEvent) =>
        acts.openSession(one.harness, one.id, event)}>${one.name}</a>${one.where === null ? nothing
        : html` <span class="dim">${one.where}</span>`}<span class="fig">${one.figure}</span></li>`)}</ul>`}
    ${model.sessionsAll === null ? nothing : html`<p class="dim" data-part="sessions-all">${model.sessionsAll}</p>`}
  </aside>`;
}

/** The tab: the heading, the bars and the calendar beside the inspector, then the
 * 53-week map. With no window to cut, the Cost rows and the map alone. */
export function windowsView(facts: WindowsFacts, acts: WindowsActs) {
  const { reads, row, today } = facts;
  const periods = good(reads.periods);
  const period = pickedPeriod(periods, picked);
  const costOnly = facts.cost === null ? nothing : html`<dl class="costs" data-part="cost">${facts.cost.rows.map((one) =>
    html`<div data-cost=${one.key}><dt>${one.label}</dt><dd title=${one.why ?? nothing}>${one.figure}</dd></div>`)}</dl>`;
  if (row === null || periods === null || period === null) {
    return html`<div class="wins" data-part="windows">${row === null ? costOnly : nothing}${facts.map}</div>`;
  }
  const model = windowBars(periods, measure, picked, row);
  const heat = good(reads.heat);
  const cal = heat === null ? null : calendarModel(periods, heat, today, picked);
  const inspected = inspectorModel({
    periods, period, row, today, models: good(reads.models), used: good(reads.used), sessions: good(reads.sessions),
    name: acts.name,
  });
  return html`<div class=${reads.stale ? "wins stale" : "wins"} data-part="windows">
    <h2 class="wh" data-part="heading">${windowsHeading(periods)}</h2>
    <div class="wgrid">
      <div class="wmain">
        ${model === null ? html`<p class="none">${periods.reason ?? ""}</p>` : html`
          <div class="chartl"><moxi-ui-switch label="Bars show" value=${measure}
              @moxi-switch-change=${(event: CustomEvent<{ value: string }>) => {
                measure = event.detail.value === "output" ? "output" : "cost";
                acts.update();
              }}>${MEASURES.map((one) => html`<moxi-ui-segment value=${one.key}>${one.label}</moxi-ui-segment>`)}</moxi-ui-switch>
            <button type="button" class="act" data-part="table-toggle"
              @click=${() => { barsTabled = !barsTabled; acts.update(); }}>${barsTabled ? CHART : TABLE}</button></div>
          ${barsTabled ? table(model.table) : bars(model, acts)}
          ${legend(model)}
          ${model.note === null ? nothing : html`<p class="chartc" data-part="percent-note">${model.note}</p>`}
          ${model.projected === null ? nothing : html`<p class="chartc dim" data-part="projected">${model.projected}</p>`}`}
        ${cal === null ? nothing : html`<section class="wcalg" data-part="calendar-group">
          <div class="chartl"><span class="chartn">${CALENDAR_LABEL}</span>
            <button type="button" class="act" data-part="table-toggle"
              @click=${() => { calendarTabled = !calendarTabled; acts.update(); }}>${calendarTabled ? CHART : TABLE}</button></div>
          ${calendarTabled ? table(cal.table) : calendar(cal, acts)}</section>`}
      </div>
      ${inspector(inspected, facts.cost, acts)}
    </div>
    ${facts.map}
  </div>`;
}

export const WINDOWS_STYLES = css`
  .wins { max-width: 1000px; transition: opacity 180ms ease; }
  .wins.stale { opacity: 0.6; }
  .wins .wh { margin: 0 0 8px; font-size: 14px; font-weight: 600; line-height: 20px; }
  .wgrid { display: flex; flex-wrap: wrap; gap: 18px 28px; align-items: flex-start; margin-bottom: 14px; }
  .wmain { flex: 1 1 520px; min-width: 0; }
  .wins .chartl { align-items: center; }
  svg.wbars .wb { cursor: pointer; outline: none; }
  svg.wbars .wb .hit { fill: transparent; }
  svg.wbars .wb:focus-visible .hit { stroke: var(--moxi-accent); stroke-width: 1; }
  svg.wbars text.pc { fill: var(--moxi-text); }
  svg.wbars line.usual { stroke: var(--moxi-text-dim); stroke-dasharray: 4 3; }
  svg.wbars text.usual { fill: var(--moxi-text-dim); }
  .wcalg { margin-top: 12px; }
  svg.wcal .hc { cursor: pointer; }
  svg.wcal .pk { fill: none; stroke: var(--moxi-text-dim); stroke-width: 1; }
  .winsp { flex: 0 1 300px; min-width: 240px; font-size: var(--moxi-font-size-sm); line-height: 18px; }
  .winsp h3 { margin: 0 0 2px; font-size: 14px; font-weight: 600; line-height: 20px; }
  .winsp h4 { margin: 12px 0 4px; font-size: var(--moxi-font-size-sm); font-weight: 600; }
  .winsp dl, .wins dl.costs { margin: 8px 0 0; }
  .winsp dl div, .wins dl.costs div { display: flex; justify-content: space-between; gap: 12px; }
  .winsp dt { color: var(--moxi-text-dim); }
  .winsp dd, .wins dl.costs dd { margin: 0; font-variant-numeric: tabular-nums; }
  .winsp ul { margin: 0; padding: 0; list-style: none; }
  .winsp li { display: flex; gap: 6px; align-items: baseline; }
  .winsp li a { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .winsp li .fig { margin-left: auto; font-variant-numeric: tabular-nums; }
  .winsp > p.dim { margin-top: 4px; }
`;
