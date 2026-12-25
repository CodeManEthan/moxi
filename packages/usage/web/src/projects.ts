// The Projects tab (Folders where projects is not installed): its reads and its view. The
// model (`projects-model.ts`) words everything; this file reads, holds the tab's own state
// and places what the model returns:
//
//   div[data-part=projects]       two sections side by side, one under the other on a
//                                 phone, each its heading over one box (`.moxi-box`):
//     section[data-part=charts]   the range's dearest places, one small chart each on one
//                                 scale, by day or by month, the leading window's periods
//                                 shaded, a long name wrapping whole; `Table` at the head's
//                                 right puts the charts' figures in their place, in the
//                                 kit's table look. A chart opens Sessions filtered to its
//                                 place.
//     section[data-part=places]   the places of the tab's range, dearest first, the range
//                                 select at the head's right and the two days under it
//                                 while they are picked; the table in the kit's look, a
//                                 long name wrapping whole, its count under it, or with no
//                                 place an empty state with the project icon; a row opens
//                                 Sessions filtered to it; `Table` opens every figure of
//                                 those places in a box of their own under them
//
// The tab's range and what it has open are held for the document's life. Its reads are
// made once the tab is first shown, and follow the day, the leading window's opening and
// the range from then on.

import { css, html, nothing, svg } from "lit";
import type { TemplateResult } from "lit";
import { times } from "/m/ui/client.js";
import type { ApiResult } from "/m/ui/client.js";

import type { Table } from "./chart-model.ts";
import { Feed, parseReport } from "./feed.ts";
import type { DayRow, ProjectRow, Report } from "./feed.ts";
import { customRange } from "./filter-model.ts";
import type { PageState } from "./filter-model.ts";
import type { OtherRead } from "./frame-model.ts";
import { READING } from "./frame-model.ts";
import {
  chartedPlaces, chartPath, choiceRange, customDays, CUSTOM, placeKey, placeName, projectsModel, projectsPaths, rangeChoices,
  rangeInForce,
} from "./projects-model.ts";
import type { PlaceChart, ProjectsModel, TabRange, TabRangeKey } from "./projects-model.ts";
import { HIDE_TABLE, TABLE } from "./sections-model.ts";

/** What the tab has set and open, held for the document's life. */
const held = {
  range: { kind: "window" } as TabRange,
  /** The charts' table stands in their place. */
  chartsTable: false,
  /** Every figure of the range's places shows under the table. */
  figures: false,
  /** The range menu shows the two days of a range of one's own. */
  custom: false,
};

/** What the page lends the view: how a place opens Sessions, the address it links to, and
 * how a table is drawn. */
export interface ProjectsActs {
  sessionsHref: string;
  open(event: MouseEvent, patch: Partial<PageState>): void;
  table(table: Table): unknown;
}

/** The tab's reads, each once by its path: the places of the range and window, and each
 * charted place's periods. */
export class ProjectsTab {
  #read: (path: string) => Promise<ApiResult>;
  #onChange: () => void;
  #feeds = new Map<string, Feed<Report<ProjectRow | DayRow>>>();
  #paths: ReturnType<typeof projectsPaths> | null = null;
  #charts: { key: string; name: string; path: string }[] = [];
  #folders = false;
  #shown = false;

  constructor(read: (path: string) => Promise<ApiResult>, onChange: () => void) {
    this.#read = read;
    this.#onChange = onChange;
  }

  #readOf<V>(path: string | null): Feed<V> | null {
    return path === null ? null : (this.#feeds.get(path) as Feed<V> | undefined) ?? null;
  }

  /** Makes the reads the tab needs now, once it has been shown: `shown` says it is open. */
  follow(shown: boolean, opened: string | null, today: string, folders: boolean): void {
    this.#shown ||= shown;
    if (!this.#shown) return;
    const paths = projectsPaths(held.range, opened, today, folders);
    const places = this.#readOf<Report<ProjectRow>>(paths.table)?.value ?? null;
    const charts = chartedPlaces(places, folders).map((row) => ({
      key: placeKey(row, folders) as string, name: placeName(row, folders, places?.home),
      path: chartPath(row, folders, held.range, opened, today, times) as string,
    }));
    const wanted = new Set([paths.table, ...(paths.window === null ? [] : [paths.window]),
                            ...charts.map((chart) => chart.path)]);
    const lastTable = this.#paths === null ? null : this.#readOf<Report<ProjectRow>>(this.#paths.table)?.value ?? null;
    for (const [path, feed] of this.#feeds) {
      if (wanted.has(path)) continue;
      feed.close();
      this.#feeds.delete(path);
    }
    for (const path of wanted) {
      if (this.#feeds.has(path)) continue;
      const feed = new Feed<Report<ProjectRow | DayRow>>(() => this.#read(path), parseReport<ProjectRow | DayRow>, this.#onChange);
      if (path === paths.table) feed.hold(lastTable);
      this.#feeds.set(path, feed);
      void feed.refresh();
    }
    this.#paths = paths;
    this.#charts = charts;
    this.#folders = folders;
  }

  /** Every read, each once. */
  feeds(): Feed<unknown>[] {
    return [...this.#feeds.values()];
  }

  /** The reads for the lines at the foot when one fails. */
  others(): OtherRead[] {
    const paths = this.#paths;
    if (paths === null) return [];
    const noun = this.#folders ? "folders" : "projects";
    const named: [string, string | null][] = [
      [`The ${noun} of this window`, paths.window], [`The ${noun} of the range`, paths.table],
      ...this.#charts.map((chart): [string, string] => [`The chart of ${chart.name}`, chart.path])];
    const seen = new Set<string>();
    return named.flatMap(([what, path]) => {
      const read = this.#readOf<unknown>(path);
      if (path === null || read === null || seen.has(path)) return [];
      seen.add(path);
      return [{ what, read, report: true }];
    });
  }

  refresh(): void {
    for (const feed of this.#feeds.values()) void feed.refresh();
  }

  close(): void {
    for (const feed of this.#feeds.values()) feed.close();
    this.#feeds.clear();
    this.#paths = null;
    this.#shown = false;
  }

  /** The tab's model at the reads' answers. */
  model(opened: string | null, today: string, folders: boolean): ProjectsModel | null {
    const paths = this.#paths;
    if (paths === null) return null;
    const value = (path: string | null) => this.#readOf<Report<ProjectRow>>(path)?.value ?? null;
    return projectsModel({
      range: held.range, opened, today, folders, window: value(paths.window), table: value(paths.table),
      daily: new Map(this.#charts.map((chart) => [chart.key, this.#readOf<Report<DayRow>>(chart.path)?.value ?? null])),
    }, times);
  }

  /** The tab. */
  view(opened: string | null, today: string, folders: boolean, acts: ProjectsActs): TemplateResult | typeof nothing {
    const model = this.model(opened, today, folders);
    if (model === null) return nothing;
    const table = this.#readOf<unknown>(this.#paths?.table ?? null);
    const toggle = (key: "chartsTable" | "figures", part: string) => html`<button type="button" class="act"
      data-part=${part} aria-expanded=${String(held[key])}
      @click=${() => { held[key] = !held[key]; this.#onChange(); }}>${held[key] ? HIDE_TABLE : TABLE}</button>`;
    return html`<div class="prj" data-part="projects">
      <section class="moxi-section pcharts" data-part="charts">
        <div class="moxi-section-head"><h2>${model.chartsHeading}</h2><span class="moxi-note">${model.chartsNote}</span>
          ${model.charts.length ? html`<span class="moxi-section-acts">${toggle("chartsTable", "charts-table")}</span>` : nothing}</div>
        ${model.charts.length === 0 ? html`<p class="dim">${table?.loading ? READING : nothing}</p>`
          : held.chartsTable ? html`<div class="moxi-box">${acts.table(model.chartsTable)}</div>`
          : html`<div class="moxi-box"><div class="mult">${model.charts.map((chart) => this.#chart(chart, model, acts))}</div></div>`}
      </section>
      <section class="moxi-section ptable" data-part="places">
        <div class="moxi-section-head"><h2>${model.tableHeading}</h2><span class="moxi-section-acts">${
          this.#range(opened, today)}</span></div>
        ${held.custom || held.range.kind === "custom" ? this.#custom(opened, today) : nothing}
        ${model.rows === null ? html`<p class="dim">${table?.loading ? READING : nothing}</p>`
          : model.rows.length === 0 ? html`<moxi-ui-empty data-part="count" icon="project" line=${model.count ?? nothing}></moxi-ui-empty>`
          : html`<div class="moxi-box"><div class="scroll" data-part="place-scroll"><table
            class=${table?.stale ? "moxi-table stale" : "moxi-table"} data-part="place-rows">
            <thead><tr><th data-col="name">${model.column}</th><th class="moxi-num" data-col="cost">Cost</th><th
              class="moxi-num" data-col="output">Output</th></tr></thead>
            <tbody>${model.rows.map((row) => {
              const patch = row.patch;
              const name = patch === null ? html`<span title=${row.title ?? nothing}>${row.name}</span>`
                : html`<a class="go" href=${acts.sessionsHref} title=${row.title ?? nothing}
                    @click=${(event: MouseEvent) => acts.open(event, patch)}>${row.name}</a>`;
              return html`<tr data-row=${row.key}><td class="pn" data-col="name">${name}</td>
                <td class="moxi-num" data-col="cost" title=${row.why ?? nothing}>${row.cost}</td><td class="moxi-num"
                  data-col="output">${row.output}</td></tr>`;
            })}</tbody>
          </table></div></div>
          <p class="dim pcount" data-part="count">${model.count}</p>
          ${model.figures === null ? nothing : html`<p class="acts">${toggle("figures", "figures-toggle")}</p>
            ${held.figures ? html`<div class="moxi-box">${acts.table(model.figures)}</div>` : nothing}`}`}
      </section>
    </div>`;
  }

  #chart(chart: PlaceChart, model: ProjectsModel, acts: ProjectsActs) {
    const patch = chart.patch;
    const from = model.shadeFrom;
    const plot = html`<span class="plot">
      ${from === null ? nothing : html`<svg class="shade" viewBox="0 0 100 1" preserveAspectRatio="none" aria-hidden="true">${
        svg`<rect x=${from * 100} y="0" width=${100 - from * 100} height="1"></rect>`}</svg>`}
      ${chart.values === null ? nothing : html`<moxi-ui-spark values=${chart.values.join(" ")} min="0"
        max=${String(model.top > 0 ? model.top : 1)} label=${chart.label}></moxi-ui-spark>`}
    </span>`;
    const body = html`<span class="nm" data-part="place-name">${chart.name}</span>
      <span class="vv" data-part="place-figure" title=${chart.why ?? nothing}>${chart.figure}</span>${plot}`;
    return patch === null ? html`<div class="pc" data-chart=${chart.key}>${body}</div>`
      : html`<a class="pc" data-chart=${chart.key} href=${acts.sessionsHref}
          @click=${(event: MouseEvent) => acts.open(event, patch)}>${body}</a>`;
  }

  #range(opened: string | null, today: string) {
    const shown = held.custom ? "custom" : rangeInForce(held.range, opened).kind;
    const pick = (event: Event) => {
      const key = (event.target as HTMLSelectElement).value as TabRangeKey;
      if (key === "custom") {
        held.custom = true;
      } else {
        held.custom = false;
        held.range = choiceRange(key);
      }
      this.#onChange();
    };
    return html`<select aria-label="Range" data-part="range" @change=${pick}>
      ${rangeChoices(opened).map((choice) => html`<option value=${choice.key} ?selected=${choice.key === shown}>${choice.label}</option>`)}
    </select>`;
  }

  #custom(opened: string | null, today: string) {
    const days = customDays(held.range, opened, today);
    const set = (event: Event) => {
      event.preventDefault();
      const form = event.target as HTMLFormElement;
      const since = (form.elements.namedItem("since") as HTMLInputElement).value;
      const until = (form.elements.namedItem("until") as HTMLInputElement).value;
      const range = customRange(since, until);
      if (range === null) return;
      held.range = range;
      held.custom = false;
      this.#onChange();
    };
    return html`<form class="pcustom" data-part="custom" @submit=${set}>
      <label>${CUSTOM.split(" ")[0]} <input type="date" name="since" .value=${days.since} max=${today}></label>
      <label>to <input type="date" name="until" .value=${days.until} max=${today}></label>
      <button type="submit" class="moxi-button moxi-small">Set</button>
    </form>`;
  }
}

/** The tab's styles, beside the page's own. What the kit does not draw is drawn here, in
 * the theme's tokens: the fields' height, a table that goes to its box's edges inside its
 * round corners, the charts' grid, and the names that wrap whole. */
export const PROJECTS_STYLES = css`
  .prj { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 360px); gap: 32px; align-items: start; }
  .prj .moxi-section { margin: 0; }
  .prj .moxi-section-head { min-height: 36px; }
  .prj .moxi-section-head .act { color: var(--moxi-text-dim); }
  .prj :is(select, input[type=date]) { box-sizing: border-box; height: 36px; max-width: 100%; padding: 0 8px;
                                       border: 1px solid var(--moxi-border-strong); border-radius: var(--moxi-radius);
                                       background-color: var(--moxi-bg-raised); color: var(--moxi-text); font: inherit;
                                       font-size: var(--moxi-font-size-sm); }
  .mult { display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap: 16px 24px; padding: 16px; }
  .pc { display: block; min-width: 0; color: var(--moxi-text); text-decoration: none; }
  .pc .nm { display: block; font-size: 14px; line-height: 20px; font-weight: 600; overflow-wrap: anywhere; }
  .pc .vv { display: block; font-size: var(--moxi-font-size-sm); line-height: 18px; color: var(--moxi-text-dim);
            font-variant-numeric: tabular-nums; }
  a.pc:hover .nm, a.pc:focus-visible .nm { text-decoration: underline; }
  .plot { position: relative; display: block; height: 62px; margin-top: 4px; border-bottom: 1px solid var(--moxi-border); }
  .plot .shade { position: absolute; inset: 0; width: 100%; height: 100%; }
  .plot .shade rect { fill: var(--moxi-bg-sunken); }
  .plot moxi-ui-spark { position: absolute; inset: 0; display: block; --moxi-spark-width: 100%; --moxi-spark-height: 100%; }
  /* The range select and custom days as Prices draws them, which reads these rules; the
     Projects tab draws its own as fields, below. */
  .prange { margin-left: auto; font: inherit; font-size: var(--moxi-font-size-sm); color: var(--moxi-text);
            background: var(--moxi-bg); border: 1px solid var(--moxi-border-strong); border-radius: var(--moxi-radius); }
  .pcustom { display: flex; flex-wrap: wrap; gap: 6px 10px; align-items: center; margin: 0 0 8px;
             font-size: var(--moxi-font-size-sm); color: var(--moxi-text-dim); }
  .pcustom input { font: inherit; color: var(--moxi-text); background: var(--moxi-bg);
                   border: 1px solid var(--moxi-border-strong); border-radius: var(--moxi-radius); }
  .pcustom .act { color: var(--moxi-accent); }
  .prj .pcustom { margin: 0 0 12px; }
  /* A table that is all its box holds goes to the box's edges, and scrolls inside its round
     corners. */
  .prj .moxi-box > .scroll { padding: 0; border-radius: calc(var(--moxi-radius-lg) - 1px); }
  /* A header that is a place's own name keeps its letters as written. */
  .pcharts .moxi-table th:not(:first-child) { text-transform: none; letter-spacing: normal; }
  .prj .moxi-table td a.go { color: var(--moxi-text); text-decoration: none; }
  .prj .moxi-table td a.go:focus-visible { text-decoration: underline; }
  /* The figures take the width they need and keep one line; the name takes what is left
     and wraps, whole. */
  .ptable { min-width: 0; }
  .ptable .moxi-table td.pn { width: 100%; white-space: normal; overflow-wrap: anywhere; }
  .prj .moxi-table.stale { opacity: 0.6; }
  .pcount { padding: 8px 0 0; font-size: var(--moxi-font-size-sm); line-height: 18px; }
  .ptable .acts { padding: 4px 0 8px; }
  @media (max-width: 720px) {
    .prj { grid-template-columns: minmax(0, 1fr); }
  }
`;
