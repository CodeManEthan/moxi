// Overview's pieces as the page draws them, each from its model in overview-model.ts:
//
//   section[data-part=head]     the leading window: `38% left of Claude's week`, its line
//                               of times with `how this is worked out` (its working
//                               opened under it), the burn-up curve with the pace fan
//                               (svg[data-part=curve]), a line for each other window
//                               (div[data-part=others]); beside it the basis switch and
//                               the pace sentence (div[data-part=pace])
//   p[data-part=fill]           the window that fills before it resets, while the band
//                               above the strip holds something else
//   section[data-part=cost-figure]  this window's cost so far, its trend on the last
//                               window at the same point, and the spark of each window's
//                               cost to that point
//
// The view words nothing itself; the acts it offers come back through `OverviewActs`.
// The basis picked is Overview's own state, kept for the document's life.

import { css, html, nothing, svg } from "lit";
import type { TemplateResult } from "lit";
import type { SwitchChange } from "/m/ui/client.js";

import { addressPath, limitAddress, NOTHING_OPEN } from "./address-model.ts";
import type { Address } from "./address-model.ts";
import type { FillLine } from "./frame-model.ts";
import { basisLabel, DEFAULT_BASIS } from "./overview-model.ts";
import type { Basis, CostFigure, CurveDraw, Head, OtherLine, PaceWords } from "./overview-model.ts";

/** Overview's own state, held for the document's life as the filters are. */
export const overviewState: { basis: Basis } = { basis: DEFAULT_BASIS };

export const HOW = "how this is worked out";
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
}

export const OVERVIEW_STYLES = css`
  .ov-head { display: grid; grid-template-columns: minmax(0, 1fr) 360px; gap: 8px 32px; padding: 4px 2px 12px;
             border-bottom: 1px solid var(--moxi-border); }
  .ov-main { min-width: 0; }
  .ov-left { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 10px; margin: 0; }
  .ov-big { font-size: 40px; line-height: 46px; font-weight: 600; letter-spacing: -0.01em; color: var(--moxi-text);
            font-variant-numeric: tabular-nums; }
  .ov-of { font-size: 16px; line-height: 22px; color: var(--moxi-text); }
  .ov-sub { margin: 2px 0 0; font-size: var(--moxi-font-size-sm); line-height: 18px; color: var(--moxi-text-dim); }
  .ov-sub a, .ov-act { margin-left: 6px; padding: 0; border: 0; background: none; font: inherit;
                       color: var(--moxi-accent); text-decoration: none; cursor: pointer; }
  svg.ov-curve { display: block; max-width: 100%; height: auto; margin: 10px 0 4px; overflow: visible; }
  svg.ov-curve text { fill: var(--moxi-text-faint); font-size: 11px; font-family: var(--moxi-font-sans);
                      font-variant-numeric: tabular-nums; }
  svg.ov-curve text.now { fill: var(--moxi-text); font-weight: 600; }
  svg.ov-curve text.end { fill: var(--moxi-text-faint); }
  svg.ov-curve text.end.chosen { fill: var(--moxi-text); font-weight: 600; }
  svg.ov-curve text.reset { fill: var(--moxi-text-dim); }
  svg.ov-curve .grid { stroke: var(--moxi-border); stroke-width: 1; }
  svg.ov-curve .tick { stroke: var(--moxi-border-strong); stroke-width: 1; }
  svg.ov-curve .even { stroke: var(--moxi-text-faint); stroke-width: 1; stroke-dasharray: 2 4; }
  svg.ov-curve .run { fill: none; stroke: var(--moxi-text); stroke-width: 2; stroke-linejoin: round; }
  svg.ov-curve .gap { stroke: var(--moxi-text-dim); stroke-width: 1.4; stroke-dasharray: 1 4; }
  svg.ov-curve .resetl { stroke: var(--moxi-border-strong); stroke-width: 1; }
  svg.ov-curve .dot { fill: var(--moxi-text); }
  svg.ov-curve .fan { stroke: var(--moxi-text-faint); stroke-width: 1.2; stroke-dasharray: 3 4; }
  svg.ov-curve .fan.chosen { stroke: var(--moxi-text); stroke-width: 2; stroke-dasharray: 6 3; }
  svg.ov-curve .fan.chosen.fills { stroke: var(--moxi-warn); }
  svg.ov-curve .full { fill: var(--moxi-bg); stroke: var(--moxi-text-faint); stroke-width: 1.5; }
  svg.ov-curve .full.chosen { fill: var(--moxi-warn); stroke: var(--moxi-warn); }
  svg.ov-curve .unused { fill: var(--moxi-text); fill-opacity: 0.06; }
  .ov-others { display: grid; grid-template-columns: max-content minmax(0, 1fr) auto; gap: 2px 14px; align-items: center;
               padding: 4px 0 0; font-size: 14px; line-height: 20px; }
  .ov-others .nm { font-weight: 600; }
  .ov-others .ln { min-width: 0; color: var(--moxi-text-dim); }
  .ov-others .ln b { font-weight: 600; color: var(--moxi-text); }
  .ov-others a.ln { text-decoration: none; cursor: pointer; }
  .ov-others .faint { color: var(--moxi-text-faint); }
  .ov-others .work { grid-column: 1 / -1; }
  .ov-pace { min-width: 0; font-size: var(--moxi-font-size-sm); line-height: 18px; color: var(--moxi-text-dim); }
  .ov-pace p { margin: 8px 0 0; }
  .ov-pace .say { font-size: 16px; line-height: 22px; font-weight: 600; color: var(--moxi-text); }
  .ov-fill { margin: 10px 2px 0; font-size: 14px; line-height: 20px; color: var(--moxi-text-dim); }
  .ov-fill b { font-weight: 600; color: var(--moxi-text); }
  .ov-cost { display: flex; flex-wrap: wrap; align-items: baseline; gap: 2px 10px; padding: 12px 2px;
             border-bottom: 1px solid var(--moxi-border); font-size: 14px; line-height: 20px; }
  .ov-cost .cap { flex-basis: 100%; font-size: var(--moxi-font-size-sm); line-height: 18px; color: var(--moxi-text-dim); }
  .ov-cost .fig { font-size: 20px; line-height: 26px; font-weight: 600; font-variant-numeric: tabular-nums; }
  .ov-cost .tr { color: var(--moxi-text-dim); }
  .ov-cost moxi-ui-spark { align-self: center; }
  @media (max-width: 720px) {
    .ov-head { grid-template-columns: minmax(0, 1fr); }
    .ov-big { font-size: 32px; line-height: 38px; }
  }
`;

/** A link that opens a window's working, or closes it while it is open. */
function howLink(opens: { harness: string; limit: string; minutes: number }, open: boolean, acts: OverviewActs,
                 text: string = HOW) {
  const target = open ? NOTHING_OPEN : limitAddress(opens.harness, opens.limit, opens.minutes);
  return html`<a href=${addressPath(target)} data-part="how" aria-expanded=${String(open)}
    @click=${(event: MouseEvent) => acts.follow(event, target)}>${open ? CLOSE_HOW : text}</a>`;
}

/** The leading window's head: its percent, its times, the curve and the other windows'
 * lines, and beside them the basis switch and the pace sentence. */
export function headView(facts: {
  head: Head; lead: { harness: string; limit: string; minutes: number } | null; openKey: string | null;
  curve: CurveDraw | null; others: OtherLine[]; pace: PaceWords | null; offered: Basis[]; basis: Basis | null;
  recentMinutes: number | null;
}, acts: OverviewActs) {
  const { head, curve, pace } = facts;
  const open = facts.openKey === head.key;
  return html`<section class="ov-head" data-part="head" data-limit=${head.key}>
    <div class="ov-main">
      <p class="ov-left"><span class="ov-big" data-part="left">${head.left}</span><span class="ov-of">${head.of}</span></p>
      <p class="ov-sub" data-part="sub">${head.sub}${facts.lead === null ? nothing : howLink(facts.lead, open, acts)}</p>
      ${open ? acts.working(head.key) : nothing}
      ${curve === null ? nothing : curveView(curve)}
      ${facts.others.length === 0 ? nothing : othersView(facts.others, facts.openKey, acts)}
    </div>
    ${pace === null || facts.basis === null ? nothing : html`<div class="ov-pace" data-part="pace">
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
      y2=${draw.even.to.y}></line><text x=${draw.even.label.x - 4} y=${draw.even.label.y - 8} text-anchor="end">even pace</text>`}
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
        r=${line.chosen ? 4 : 3}></circle>` : nothing}
      <text class=${line.chosen ? "end chosen" : "end"} x=${line.end.x} y=${line.end.y}
        text-anchor=${line.end.anchor}>${line.end.text}</text></g>`)}
    <circle class="dot" cx=${draw.newest.x} cy=${draw.newest.y} r="4"></circle>
    <text class="now" data-part="newest" x=${draw.newest.x - 8} y=${draw.newest.y - 10} text-anchor="end">${draw.newest.text}</text>
  `}</svg>`;
}

/** The other windows' lines: the harness's name, the percent left and its times, a bar. */
export function othersView(lines: OtherLine[], openKey: string | null, acts: OverviewActs) {
  return html`<div class="ov-others" data-part="others">${lines.map((line) => {
    const open = openKey === line.key;
    const words = html`${line.left === null ? nothing : html`<b>${line.left}</b> `}${line.of}${
      line.when === null ? nothing : html`, ${line.when}`}${line.flat === null ? nothing
      : html` <span class="faint">· ${line.flat}</span>`}`;
    const target = line.opens === null ? null
      : open ? NOTHING_OPEN : limitAddress(line.opens.harness, line.opens.limit, line.opens.minutes);
    return html`<span class="nm">${line.name ?? nothing}</span>
      ${target === null ? html`<span class="ln" data-limit=${line.key}>${words}</span>`
        : html`<a class="ln" data-limit=${line.key} href=${addressPath(target)} aria-expanded=${String(open)}
          @click=${(event: MouseEvent) => acts.follow(event, target)}>${words}</a>`}
      ${line.meter === null ? html`<span></span>` : html`<moxi-ui-meter value=${line.meter.value}
        tick=${line.meter.tick ?? nothing} tone=${line.meter.warn ? "warn" : nothing}
        label=${line.meter.label}></moxi-ui-meter>`}
      ${open ? html`<div class="work">${acts.working(line.key)}</div>` : nothing}`;
  })}</div>`;
}

/** The fill line, drawn in Overview while the band holds something else. */
export function fillView(fill: FillLine) {
  return html`<p class="ov-fill" data-part="fill" role="status"><b>${fill.lead}</b>${fill.rest}.</p>`;
}

/** This window's cost so far, its trend and its spark. */
export function costFigureView(cost: CostFigure, notWhole: (why: string | null) => unknown) {
  return html`<section class="ov-cost" data-part="cost-figure">
    <span class="cap">${cost.caption}</span>
    <span class="fig" data-part="figure">${cost.figure}${notWhole(cost.why)}</span>
    ${cost.trend === null ? nothing : html`<span class="tr" data-part="trend" title=${cost.trend.title}>${cost.trend.words}</span>`}
    ${cost.spark === null ? nothing : html`<moxi-ui-spark values=${cost.spark.values} label=${cost.spark.label}
      title=${cost.spark.title ?? nothing}></moxi-ui-spark>`}
  </section>`;
}
