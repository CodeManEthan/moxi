// Overview's pieces as the page draws them, each from its model in overview-model.ts:
//
//   section[data-part=head]     a tile per window (div[data-part=tiles]): the leading
//                               window's first, `38% left of Claude's week` with its meter
//                               and its line of times with `how this is worked out` (its
//                               working opened under the tiles), then one for each other
//                               window (div[data-part=others]); under them one box
//                               (div[data-part=run]) with the burn-up curve and the pace
//                               fan (svg[data-part=curve]), beside it the basis switch and
//                               the pace sentence (div[data-part=pace]). No tile or meter
//                               takes a state's colour.
//   p[data-part=fill]           the window that fills before it resets, while the band
//                               above the strip holds something else
//   section[data-part=cost-figure]  this window's cost so far, its trend on the last
//                               window at the same point, and the spark of each window's
//                               cost to that point
//
//   section[data-group=looks]   what needs a look: the running sessions past their 2×
//                               mark (`Compare them` for two) in a box, then the models
//                               with no price as one notice (moxi-ui-notice[data-notice=
//                               unpriced]), `Price it` under it where the page offers acts
//   section[data-group=buys]    what the rest of the window buys, `how this is worked out`
//                               opening its working (ul[data-part=working])
//   div[data-part=history-top]  over the daily chart: the dearest session since the
//                               window opened, and the Cost / Tokens and split switches
//   section[data-group=calendar]  the last windows, a column each, or its table
//   section[data-group=dearest] the window's dearest sessions, their count and cost, and
//                               `All sessions`
//
// The view words nothing itself; the acts it offers come back through `OverviewActs`.
// The basis, the chart's measure and split, and what is opened are Overview's own state,
// kept for the document's life.

import { css, html, nothing, svg } from "lit";
import type { TemplateResult } from "lit";
import type { SwitchChange } from "/m/ui/client.js";

import { addressPath, limitAddress, NOTHING_OPEN, sessionAddress, SESSIONS } from "./address-model.ts";
import { compareAddress } from "./compare-model.ts";
import type { Address } from "./address-model.ts";
import { calendarChart, calendarTable } from "./calendar.ts";
import { CALENDAR_LABEL } from "./calendar-model.ts";
import type { Calendar } from "./calendar-model.ts";
import { CHART, TABLE } from "./chart-model.ts";
import type { FillLine } from "./frame-model.ts";
import { PRICE_IT } from "./price-form-model.ts";
import {
  ALL_SESSIONS, basisLabel, BUYS_LABEL, CHART_SHOWS, COMPARE_THEM, DEAREST_SESSION, DEAREST_WINDOW, DEFAULT_BASIS, EVEN_WORDS,
  HOW_WORKED, NEEDS_LOOK, SPLIT_BY,
} from "./overview-model.ts";
import type {
  Basis, Buys, CostFigure, CurveDraw, Dearest, Head, historySwitches, HistorySplit, Look, OtherLine, PaceWords,
  UnpricedModel, UnpricedNotice,
} from "./overview-model.ts";

/** Overview's own state, held for the document's life as the filters are. */
export const overviewState: {
  basis: Basis; measure: "cost" | "tokens"; split: HistorySplit; buysOpen: boolean; calendarTable: boolean;
} = { basis: DEFAULT_BASIS, measure: "cost", split: "class", buysOpen: false, calendarTable: false };

export const CLOSE_HOW = "Close";
export const PACE_FROM = "Pace from";

/** What the view hands back to the page. */
export interface OverviewActs {
  /** A plain press on a link opens its address in place. */
  follow(event: MouseEvent, address: Address): void;
  /** The basis switch was moved, or `Show that pace` pressed. */
  pickBasis(basis: Basis): void;
  /** The lines of a window's working, opened under its line; nothing when it is closed. */
  working(key: string): TemplateResult | typeof nothing;
  /** Overview's own state was changed: draw again. */
  changed(): void;
}

export const OVERVIEW_STYLES = css`
  .ov-head { display: flex; flex-direction: column; gap: 12px; padding: 0 0 24px; }
  .ov-tiles { display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: 12px; }
  .ov-tile { display: flex; flex-direction: column; gap: 6px; }
  .ov-tile.lead { grid-column: span 2; }
  .ov-tile .moxi-label { display: block; }
  .ov-tile moxi-ui-meter { display: flex; width: 100%; --moxi-meter-width: 100%; }
  .ov-tiles .work { grid-column: 1 / -1; min-width: 0; }
  .ov-left { display: flex; flex-wrap: wrap; align-items: baseline; gap: 2px 10px; margin: 0; }
  .ov-big { font-size: var(--moxi-font-size-figure); line-height: 1.2; font-weight: 600; letter-spacing: -0.01em;
            color: var(--moxi-text); font-variant-numeric: tabular-nums; }
  .ov-of { font-size: 15px; line-height: 20px; color: var(--moxi-text); }
  .ov-sub { margin: 0; font-size: var(--moxi-font-size-sm); line-height: 18px; color: var(--moxi-text-dim); }
  .ov-sub a, .ov-act { margin-left: 6px; padding: 0; border: 0; background: none; font: inherit;
                       color: var(--moxi-accent); text-decoration: none; cursor: pointer; }
  .ov-run { display: grid; grid-template-columns: minmax(0, 1fr) 300px; gap: 16px 32px; padding: 16px; }
  .ov-main { min-width: 0; }
  svg.ov-curve { display: block; max-width: 100%; height: auto; margin: 0 0 4px; overflow: visible; }
  svg.ov-curve text { fill: var(--moxi-text-faint); font-size: 11px; font-family: var(--moxi-font-sans);
                      font-variant-numeric: tabular-nums; }
  svg.ov-curve text.now { fill: var(--moxi-text); font-weight: 600; }
  /* A fan's end label sits over every line and dot, in a halo of the box's own colour, so
     no line runs through its words. */
  svg.ov-curve text.end { fill: var(--moxi-text-faint); paint-order: stroke; stroke: var(--moxi-bg-raised);
                          stroke-width: 4px; stroke-linejoin: round; }
  svg.ov-curve text.end.chosen { fill: var(--moxi-text); font-weight: 600; }
  svg.ov-curve text.reset { fill: var(--moxi-text-dim); }
  svg.ov-curve .grid { stroke: var(--moxi-track); stroke-width: 1; }
  svg.ov-curve .tick { stroke: var(--moxi-border-strong); stroke-width: 1; }
  svg.ov-curve .even { stroke: var(--moxi-text-faint); stroke-width: 1; stroke-dasharray: 2 4; }
  svg.ov-curve .run { fill: none; stroke: var(--moxi-text); stroke-width: 2; stroke-linejoin: round; }
  svg.ov-curve .gap { stroke: var(--moxi-text-dim); stroke-width: 1.4; stroke-dasharray: 1 4; }
  svg.ov-curve .resetl { stroke: var(--moxi-border-strong); stroke-width: 1; }
  svg.ov-curve .dot { fill: var(--moxi-text); }
  svg.ov-curve .fan { stroke: var(--moxi-text-faint); stroke-width: 1.2; stroke-dasharray: 3 4; }
  svg.ov-curve .fan.chosen { stroke: var(--moxi-text); stroke-width: 2; stroke-dasharray: 6 3; }
  svg.ov-curve .full { fill: var(--moxi-bg-raised); stroke: var(--moxi-text-faint); stroke-width: 1.5; }
  svg.ov-curve .full.chosen { fill: var(--moxi-text); stroke: var(--moxi-text); }
  svg.ov-curve .unused { fill: var(--moxi-text); fill-opacity: 0.06; }
  .ov-others { display: contents; }
  .ov-others .nm { font-weight: 600; }
  .ov-others .ln { min-width: 0; font-size: var(--moxi-font-size-sm); line-height: 18px; color: var(--moxi-text-dim); }
  .ov-others .ln b { display: block; margin-bottom: 2px; font-size: 20px; line-height: 26px; font-weight: 600;
                     color: var(--moxi-text); font-variant-numeric: tabular-nums; }
  .ov-others a.ln { text-decoration: none; cursor: pointer; }
  .ov-others a.ln:hover .of { text-decoration: underline; }
  .ov-others .faint { color: var(--moxi-text-faint); }
  .ov-pace { min-width: 0; font-size: var(--moxi-font-size-sm); line-height: 18px; color: var(--moxi-text-dim); }
  .ov-pace p { margin: 8px 0 0; }
  .ov-pace .say { font-size: 16px; line-height: 22px; font-weight: 600; color: var(--moxi-text); }
  .ov-fill { margin: 0; font-size: 14px; line-height: 20px; color: var(--moxi-text-dim); }
  .ov-fill b { font-weight: 600; color: var(--moxi-text); }
  .ov-cost { display: flex; flex-wrap: wrap; align-items: baseline; gap: 2px 10px; margin: 0 0 24px; padding: 16px;
             font-size: 14px; line-height: 20px; }
  .ov-cost .cap { flex-basis: 100%; font-size: var(--moxi-font-size-sm); line-height: 18px; color: var(--moxi-text-dim); }
  .ov-cost .fig { font-size: 20px; line-height: 26px; font-weight: 600; font-variant-numeric: tabular-nums; }
  .ov-cost .tr { color: var(--moxi-text-dim); }
  .ov-cost moxi-ui-spark { align-self: center; }
  .ov-look, .ov-buys { margin: 0; }
  .ov-look + .ov-look { margin-top: 8px; }
  .ov-look b, .ov-buys b { font-weight: 600; }
  .ov-look .btn { margin-left: 10px; }
  [data-group=looks] .gl + moxi-ui-notice { margin-top: 12px; }
  .ov-unpriced { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 10px; margin: 8px 0 0; }
  .ov-unpriced b { font-weight: 600; overflow-wrap: anywhere; }
  .ov-unpriced .tk { color: var(--moxi-text-dim); }
  .ov-work { margin: 6px 0 0; padding-left: 18px; color: var(--moxi-text-dim); }
  .ov-note { margin: 6px 0 0; color: var(--moxi-text-faint); }
  .ov-top { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 6px 16px;
            margin: 0 0 6px; }
  .ov-top a, .ov-dear a { color: var(--moxi-text); text-decoration: none; }
  .ov-top .sw { display: flex; flex-wrap: wrap; gap: 6px 10px; }
  .ov-key { margin: 2px 0 0; font-size: var(--moxi-font-size-sm); color: var(--moxi-text-faint); }
  svg.ch .rst { stroke: var(--moxi-text-dim); stroke-width: 1; stroke-dasharray: 3 3; }
  svg.ch text.nw { fill: var(--moxi-text-dim); font-size: 10px; }
  .ov-dear { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 2px 16px; }
  .ov-dear .n { text-align: right; font-variant-numeric: tabular-nums; }
  .ov-dear .foot { grid-column: 1 / -1; color: var(--moxi-text-dim); }
  /* On a phone the tiles take one column, the leading window's first, and the pace comes
     under the curve. */
  @media (max-width: 720px) {
    .ov-tile.lead { grid-column: auto; }
    .ov-run { grid-template-columns: minmax(0, 1fr); }
  }
`;

/** A link that opens a window's working, or closes it while it is open. */
function howLink(opens: { harness: string; limit: string; minutes: number }, open: boolean, acts: OverviewActs,
                 text: string = HOW_WORKED) {
  const target = open ? NOTHING_OPEN : limitAddress(opens.harness, opens.limit, opens.minutes);
  return html`<a href=${addressPath(target)} data-part="how" aria-expanded=${String(open)}
    @click=${(event: MouseEvent) => acts.follow(event, target)}>${open ? CLOSE_HOW : text}</a>`;
}

/** The leading window's head: a tile for it, with its percent, meter and times, then a
 * tile for each other window; under them the curve, and beside it the basis switch and
 * the pace sentence. */
export function headView(facts: {
  head: Head; lead: { harness: string; limit: string; minutes: number } | null; openKey: string | null;
  meter: { value: number; tick: number | null; label: string } | null;
  curve: CurveDraw | null; others: OtherLine[]; pace: PaceWords | null; offered: Basis[]; basis: Basis | null;
  recentMinutes: number | null;
}, acts: OverviewActs) {
  const { head, curve, pace, meter } = facts;
  const open = facts.openKey === head.key;
  const paced = pace !== null && facts.basis !== null;
  return html`<section class="ov-head" data-part="head" data-limit=${head.key}>
    <div class="ov-tiles" data-part="tiles">
      <div class="moxi-tile ov-tile lead" data-part="lead">
        <p class="ov-left"><span class="ov-big" data-part="left">${head.left}</span><span class="ov-of">${head.of}</span></p>
        ${meter === null ? nothing : html`<moxi-ui-meter value=${meter.value} tick=${meter.tick ?? nothing}
          label=${meter.label}></moxi-ui-meter>`}
        <p class="ov-sub" data-part="sub">${head.sub}${facts.lead === null ? nothing : howLink(facts.lead, open, acts)}</p>
      </div>
      ${open ? html`<div class="work">${acts.working(head.key)}</div>` : nothing}
      ${facts.others.length === 0 ? nothing : othersView(facts.others, facts.openKey, acts)}
    </div>
    ${curve === null && !paced ? nothing : html`<div class="moxi-box ov-run" data-part="run">
      <div class="ov-main">${curve === null ? nothing : curveView(curve)}</div>
      ${!paced || pace === null || facts.basis === null ? nothing : html`<div class="ov-pace" data-part="pace">
        ${facts.offered.length < 2 ? nothing : html`<moxi-ui-switch label=${PACE_FROM} value=${facts.basis}
            @moxi-switch-change=${(event: CustomEvent<SwitchChange>) => {
              const value = event.detail?.value as Basis | undefined;
              if (value !== undefined && facts.offered.includes(value)) acts.pickBasis(value);
            }}>${facts.offered.map((basis) => html`<moxi-ui-segment value=${basis}>${
              basisLabel(basis, facts.recentMinutes ?? 60)}</moxi-ui-segment>`)}</moxi-ui-switch>`}
        <p class="say" data-part="say" data-fills=${String(pace.fills)}>${pace.say}</p>
        ${pace.need === null ? nothing : html`<p data-part="need">${pace.need}</p>`}
        ${pace.recent === null ? nothing : html`<p data-part="recent">${pace.recent.text}<button type="button" class="ov-act"
          @click=${() => acts.pickBasis("recent")}>${pace.recent.act}</button></p>`}
      </div>`}
    </div>`}
  </section>`;
}

/** The burn-up curve and the fan. */
export function curveView(draw: CurveDraw) {
  const pts = (points: { x: number; y: number }[]): string => points.map((p) => `${p.x},${p.y}`).join(" ");
  return html`<svg class="ov-curve" data-part="curve" role="img" aria-label=${draw.aria} width=${draw.width}
    height=${draw.height} viewBox="0 0 ${draw.width} ${draw.height}">${svg`
    ${draw.grid.map((line) => svg`<line class="grid" x1="34" x2=${draw.reset.x} y1=${line.y} y2=${line.y}></line>
      <text x="28" y=${line.y + 4} text-anchor="end">${line.label}</text>`)}
    ${draw.ticks.map((tick) => svg`${tick.tick ? svg`<line class="tick" x1=${tick.x} x2=${tick.x} y1=${draw.reset.bottom}
      y2=${draw.reset.bottom + 4}></line>` : nothing}${tick.label === null ? nothing : svg`<text x=${tick.labelX}
      y=${draw.height - 6} text-anchor="middle">${tick.label}</text>`}`)}
    ${draw.unused === null ? nothing : svg`<polygon class="unused" points=${pts(draw.unused)}></polygon>`}
    ${draw.even === null ? nothing : svg`<line class="even" x1=${draw.even.from.x} y1=${draw.even.from.y} x2=${draw.even.to.x}
      y2=${draw.even.to.y}></line>${draw.even.label === null ? nothing : svg`<text data-part="even" x=${draw.even.label.x}
      y=${draw.even.label.y} text-anchor="end">${EVEN_WORDS}</text>`}`}
    ${draw.gaps.map(([a, b]) => svg`<line class="gap" x1=${a.x} y1=${a.y} x2=${b.x} y2=${b.y}></line>`)}
    ${draw.runs.map((run) => run.length > 1 ? svg`<polyline class="run" points=${pts(run)}></polyline>` : nothing)}
    ${draw.gapLabel === null ? nothing : svg`<text x=${draw.gapLabel.x} y=${draw.gapLabel.y} text-anchor="middle"
      data-part="gap">${draw.gapLabel.text}</text>`}
    <line class="resetl" x1=${draw.reset.x} x2=${draw.reset.x} y1=${draw.reset.top} y2=${draw.reset.bottom}></line>
    <text class="reset" x=${draw.reset.x + 6} y=${draw.reset.bottom}>reset</text>
    ${draw.fan.map((line) => svg`<g data-basis=${line.basis} data-chosen=${String(line.chosen)}>
      <line class=${`fan${line.chosen ? " chosen" : ""}${line.fills ? " fills" : ""}`} x1=${line.from.x} y1=${line.from.y}
        x2=${line.to.x} y2=${line.to.y}></line>
      ${line.fills ? svg`<circle class=${line.chosen ? "full chosen" : "full"} cx=${line.to.x} cy=${line.to.y}
        r=${line.chosen ? 4 : 3}></circle>` : nothing}</g>`)}
    <circle class="dot" cx=${draw.newest.x} cy=${draw.newest.y} r="4"></circle>
    ${draw.fan.map((line) => line.end === null ? nothing : svg`<text class=${line.chosen ? "end chosen" : "end"}
      data-basis=${line.basis} x=${line.end.x} y=${line.end.y} text-anchor=${line.end.anchor}>${line.end.text}</text>`)}
    <text class="now" data-part="newest" x=${draw.newest.label.x} y=${draw.newest.label.y} text-anchor="end">${draw.newest.text}</text>
  `}</svg>`;
}

/** The other windows' tiles: the harness's name and the window, the percent left and
 * its times, a bar with no state's colour; an opened one's working under the tiles' row. */
export function othersView(lines: OtherLine[], openKey: string | null, acts: OverviewActs) {
  return html`<div class="ov-others" data-part="others">${lines.map((line) => {
    const open = openKey === line.key;
    const words = html`${line.left === null ? nothing : html`<b>${line.left}</b> `}<span class="of">${line.of}</span>${
      line.when === null ? nothing : html`, ${line.when}`}${line.flat === null ? nothing
      : html` <span class="faint">· ${line.flat}</span>`}`;
    const target = line.opens === null ? null
      : open ? NOTHING_OPEN : limitAddress(line.opens.harness, line.opens.limit, line.opens.minutes);
    return html`<div class="moxi-tile ov-tile" data-tile=${line.key}>
        <span class="moxi-label nm">${line.name}</span>
        ${target === null ? html`<span class="ln" data-limit=${line.key}>${words}</span>`
          : html`<a class="ln" data-limit=${line.key} href=${addressPath(target)} aria-expanded=${String(open)}
            @click=${(event: MouseEvent) => acts.follow(event, target)}>${words}</a>`}
        ${line.meter === null ? nothing : html`<moxi-ui-meter value=${line.meter.value}
          tick=${line.meter.tick ?? nothing} label=${line.meter.label}></moxi-ui-meter>`}
      </div>
      ${open ? html`<div class="work">${acts.working(line.key)}</div>` : nothing}`;
  })}</div>`;
}

/** The fill line, drawn in Overview while the band holds something else. */
export function fillView(fill: FillLine) {
  return html`<p class="ov-fill" data-part="fill" role="status"><b>${fill.lead}</b>${fill.rest}.</p>`;
}

/** This window's cost so far, its trend and its spark. */
export function costFigureView(cost: CostFigure, notWhole: (why: string | null) => unknown) {
  return html`<section class="moxi-box ov-cost" data-part="cost-figure">
    <span class="cap">${cost.caption}</span>
    <span class="fig" data-part="figure">${cost.figure}${notWhole(cost.why)}</span>
    ${cost.trend === null ? nothing : html`<span class="tr" data-part="trend" title=${cost.trend.title}>${cost.trend.words}</span>`}
    ${cost.spark === null ? nothing : html`<moxi-ui-spark values=${cost.spark.values} label=${cost.spark.label}
      title=${cost.spark.title ?? nothing}></moxi-ui-spark>`}
  </section>`;
}

/** What needs a look: each row's heavy start and the rest of its sentence in one box, with
 * `Compare them` where a row pairs two sessions, then the models with no price as one
 * waiting notice. `Price it` stands under the notice, never folded into it: alone for one
 * model, else on each model's line with its name and tokens. A model that can't be priced,
 * or a page that offers no acts, draws no button. */
export function looksView(looks: Look[], unpriced: UnpricedNotice | null, acts: OverviewActs,
                          priceIt: ((model: string) => void) | null) {
  const row = (look: Look) => {
    const target = look.compare ? compareAddress({ a: look.compare[0], b: look.compare[1] }) : null;
    return html`<p class="ov-look" data-look=${look.key}><b>${look.lead}</b>${look.rest}${target === null ? nothing
      : html`<a class="ov-act" data-part="compare-them" href=${addressPath(target)}
        @click=${(event: MouseEvent) => acts.follow(event, target)}>${COMPARE_THEM}</a>`}</p>`;
  };
  const canPrice = (model: UnpricedModel) => model.price !== null && priceIt !== null;
  const button = (model: UnpricedModel) => !canPrice(model) ? nothing
    : html`<button type="button" class="btn" data-act="price-it" @click=${() => priceIt?.(model.price as string)}>${
      PRICE_IT}</button>`;
  const line = (model: UnpricedModel, named: boolean) => html`<p class="ov-unpriced" data-unpriced=${model.model}>${
    named ? html`<b>${model.model}</b>${model.tokens === null ? nothing : html`<span class="tk">${model.tokens}</span>`}`
      : nothing}${button(model)}</p>`;
  const models = unpriced?.models ?? [];
  const lines = models.length === 1 ? (canPrice(models[0]) ? line(models[0], false) : nothing)
    : models.map((model) => line(model, true));
  return html`<section class="grp" data-group="looks">
    <div class="gk">${NEEDS_LOOK}</div>
    ${looks.length === 0 ? nothing : html`<div class="gl">${looks.map(row)}</div>`}
    ${unpriced === null ? nothing : html`<moxi-ui-notice kind="waiting" data-notice="unpriced"
      summary=${unpriced.summary} cause=${unpriced.cause}></moxi-ui-notice>${lines}`}
  </section>`;
}

/** What the rest of the window buys, and its working opened under it. */
export function buysView(buys: Buys, acts: OverviewActs) {
  const open = overviewState.buysOpen;
  const flip = () => { overviewState.buysOpen = !open; acts.changed(); };
  return html`<section class=${open ? "grp is-open" : "grp"} data-group="buys">
    <div class="gk">${BUYS_LABEL}</div>
    <div class="gl">
      <p class="ov-buys" data-part="buys"><b>${buys.lead}</b>${buys.rest}<button type="button" class="ov-act"
        data-part="how" aria-expanded=${String(open)} @click=${flip}>${open ? CLOSE_HOW : HOW_WORKED}</button></p>
      ${open ? html`<ul class="ov-work" data-part="working">${buys.working.map((line) => html`<li>${line}</li>`)}</ul>
        <p class="ov-note">${buys.note}</p>` : nothing}
    </div>
  </section>`;
}

/** Over the daily chart: the dearest session since the window opened, and the switches. */
export function historyTop(dearest: Dearest | null, switches: ReturnType<typeof historySwitches>, acts: OverviewActs) {
  const top = dearest?.rows[0] ?? null;
  const target = top === null ? null : sessionAddress(top.harness, top.session);
  const pick = <K extends string>(keys: readonly K[], set: (value: K) => void) => (event: CustomEvent<SwitchChange>) => {
    const value = event.detail?.value as K | undefined;
    if (value !== undefined && keys.includes(value)) {
      set(value);
      acts.changed();
    }
  };
  return html`<div class="ov-top" data-part="history-top">
    ${top === null || target === null ? html`<span></span>` : html`<span data-part="dearest-session">${DEAREST_SESSION}
      <a href=${addressPath(target)} @click=${(event: MouseEvent) => acts.follow(event, target)}>${top.name}</a>
      ${top.cost}</span>`}
    <span class="sw">
      <moxi-ui-switch label=${CHART_SHOWS} value=${switches.measure} data-part="measure"
        @moxi-switch-change=${pick(["cost", "tokens"] as const, (value) => { overviewState.measure = value; })}>${
        switches.measures.map((one) => html`<moxi-ui-segment value=${one.key}>${one.label}</moxi-ui-segment>`)}</moxi-ui-switch>
      <moxi-ui-switch label=${SPLIT_BY} value=${switches.split} data-part="split" ?disabled=${switches.off !== null}
        title=${switches.off ?? nothing}
        @moxi-switch-change=${pick(["class", "model", "project"] as const, (value) => { overviewState.split = value; })}>${
        switches.splits.map((one) => html`<moxi-ui-segment value=${one.key}>${one.label}</moxi-ui-segment>`)}</moxi-ui-switch>
    </span>
  </div>`;
}

/** The last windows, a column each and a cell a day, or the table in its place. */
export function calendarView(cal: Calendar, acts: OverviewActs) {
  const tabled = overviewState.calendarTable;
  const flip = () => { overviewState.calendarTable = !tabled; acts.changed(); };
  return html`<section class="grp" data-group="calendar">
    <div class="gk">${CALENDAR_LABEL}</div>
    <div class="gl">
      <div class="chartl"><span></span><button type="button" class="act" data-part="table-toggle"
        @click=${flip}>${tabled ? CHART : TABLE}</button></div>
      ${tabled ? calendarTable(cal) : calendarChart(cal)}
    </div>
  </section>`;
}

/** The window's dearest sessions, each opening its tab, their count and cost, and the
 * way to every session. */
export function dearestView(dearest: Dearest, acts: OverviewActs) {
  return html`<section class="grp" data-group="dearest">
    <div class="gk">${DEAREST_WINDOW}</div>
    <div class="gl"><div class="ov-dear" data-part="dearest">
      ${dearest.rows.map((row) => {
        const target = sessionAddress(row.harness, row.session);
        return html`<a href=${addressPath(target)} data-session=${row.session}
          @click=${(event: MouseEvent) => acts.follow(event, target)}>${row.name}</a><span class="n">${row.cost}</span>`;
      })}
      <span class="foot">${dearest.foot ?? nothing} <a href=${addressPath(SESSIONS)} data-part="all-sessions"
        @click=${(event: MouseEvent) => acts.follow(event, SESSIONS)}>${ALL_SESSIONS}</a></span>
    </div></div>
  </section>`;
}
