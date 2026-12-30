// The page's time parts: under an open round's path its bar, with the longest thing
// marked and named, and on a click each build's own bar; above the rows the box of how
// long a build usually takes. The model works everything out; this file only draws.

import { css, html, nothing } from "lit";
import type { TemplateResult } from "lit";
import { Directive, directive, PartType } from "lit/directive.js";
import type { ElementPart, PartInfo } from "lit/directive.js";

import type { Board } from "./feed.ts";
import type { Lengths } from "./model.ts";
import type { Round } from "./row-model.ts";
import {
  barWords, buildBars, buildWords, HIDE_EACH, longestWords, roundBar, SHOW_EACH, USUAL_ASK, USUAL_HIDE,
  USUAL_LABEL, usualBox, type BuildBar, type RoundBar,
} from "./time-model.ts";

/** Where a part of a bar starts and how wide it is, each a share of the bar from 0 to
 * 1, written to the element's own style: the shell's style policy refuses a style
 * attribute in markup. A width alone sizes a bar on the shared scale. */
class Share extends Directive {
  constructor(info: PartInfo) {
    super(info);
    if (info.type !== PartType.ELEMENT) throw new Error("share goes on an element");
  }

  render(_width: number, _start?: number) {
    return nothing;
  }

  override update(part: ElementPart, [width, start]: [number, number?]) {
    const style = (part.element as HTMLElement).style;
    const percent = (share: number): string => `${Math.round(Math.min(1, Math.max(0, share)) * 10000) / 100}%`;
    style.setProperty("--share", percent(width));
    if (start === undefined) style.removeProperty("--start");
    else style.setProperty("--start", percent(start));
    return nothing;
  }
}
const share = directive(Share);

const partId = (kind: string, name: string): string => `${kind}-${name.replace(/[^A-Za-z0-9]+/g, "-")}`;

/** What the page does with the time parts. */
export interface TimeHands {
  lengths: Lengths;
  /** Whether each build's time is shown for this round. */
  each: boolean;
  onEach: () => void;
}

function barTrack(bar: RoundBar, lengths: Lengths): TemplateResult {
  const whole = bar.to - bar.from;
  const at = (moment: number): number => whole > 0 ? (moment - bar.from) / whole : 0;
  const marked = bar.longest;
  return html`<span class="ttrack">
    ${bar.tiles.map((tile) => html`<i class="tpart" title=${longestWords(tile.thing, lengths)}
      ${share(at(tile.to) - at(tile.from), at(tile.from))}></i>`)}
    ${marked ? html`<i class="tpart mark" ${share(at(marked.to) - at(marked.from), at(marked.from))}></i>` : nothing}
  </span>`;
}

function buildRow(one: BuildBar, lengths: Lengths): TemplateResult {
  const words = buildWords(one, lengths);
  const whole = one.to - one.from;
  const at = (moment: number): number => whole > 0 ? (moment - one.from) / whole : 0;
  return html`<li class="trow" data-time-of=${one.stage ?? "design"}>
    <span class="tname">${one.name}</span>
    <div class="tbody">
      <div class="tline" role="img" aria-label=${words.read}>
        <span class="tscale"><span class="ttrack" ${share(one.share)}>
          ${one.pieces.map((piece) => html`<i class="tpart ${piece === one.longest ? "mark" : ""}"
            data-part=${piece.part} title=${`${piece.words}, ${lengths.duration(piece.to - piece.from)}`}
            ${share(at(piece.to) - at(piece.from), at(piece.from))}></i>`)}
        </span></span>
        <b class="ttook">${words.took}</b>
      </div>
      ${words.longest ? html`<p class="tlongest"><b>Longest:</b> ${words.longest}</p>`
        : one.note ? html`<p class="tlongest">${one.note}</p>` : nothing}
    </div>
  </li>`;
}

/** An open round's time, under its path: the bar, what was longest, and the door to
 * each build's time. Nothing where the board gives the round no bar. */
export function roundTimes(round: Round, board: Board, hands: TimeHands): TemplateResult | typeof nothing {
  const bar = roundBar(round, board, hands.lengths.now);
  if (!bar) return nothing;
  const words = barWords(bar, hands.lengths);
  const list = partId("times", round.name);
  const bars = hands.each ? buildBars(round, board, hands.lengths.now) : [];
  return html`<section class="tround" data-round-time=${round.name} aria-label=${`Time of ${round.slug}`}>
    <div class="tline" role="img" aria-label=${words.read}>
      <span class="tscale">${barTrack(bar, hands.lengths)}</span>
      <b class="ttook">${words.took}</b>
    </div>
    ${words.longest ? html`<p class="tlongest"><b>Longest:</b> ${words.longest}</p>` : nothing}
  </section>
  <div class="teach" data-each-time=${round.name}>
    <button type="button" class="link" aria-expanded=${hands.each ? "true" : "false"}
      aria-controls=${hands.each ? list : nothing} @click=${() => hands.onEach()}>${hands.each ? HIDE_EACH : SHOW_EACH}</button>
    ${hands.each ? html`<ul class="tlist" id=${list} role="list">${bars.map((one) => buildRow(one, hands.lengths))}</ul>` : nothing}
  </div>`;
}

/** What the page does with the box of usual times. */
export interface UsualHands {
  lengths: Lengths;
  open: boolean;
  project: string | null;
  /** Whether the board is still being read, so the box says that and no number. */
  reading: boolean;
  onToggle: () => void;
}

/** The link that opens the box of usual times, and the box while it is open. */
export function usualSection(board: Board, hands: UsualHands): TemplateResult {
  const box = hands.open ? usualBox(board.usual_parts, hands.project, hands.lengths, { reading: hands.reading }) : null;
  return html`<div class="usualbar"><button type="button" class="link" data-usual-toggle
      aria-expanded=${hands.open ? "true" : "false"} aria-controls=${hands.open ? "usual-box" : nothing}
      @click=${() => hands.onToggle()}>${hands.open ? USUAL_HIDE : USUAL_ASK}</button></div>
    ${box ? html`<section class="usualbox" id="usual-box" data-usual=${box.state} aria-label=${USUAL_LABEL}>
      <p class="usuallead">${box.lead}</p>
      ${box.rows.length ? html`<ul class="tlist" role="list">${box.rows.map((row) => html`<li
          class="trow ${row.slowest ? "slow" : ""}" data-usual-part=${row.part}>
        <span class="tname">${row.label}</span>
        <div class="tline">
          <span class="tscale">${row.known ? html`<span class="ttrack ${row.slowest ? "mark" : ""}"
            aria-hidden="true" ${share(row.share)}></span>` : nothing}</span>
          <span class="ttook">${row.value}</span>
        </div></li>`)}</ul>` : nothing}
      ${box.from ? html`<p class="usualfrom">${box.from}</p>` : nothing}
    </section>` : nothing}`;
}

export const TIME_STYLES = css`
  /* The link stands at the right of the sentence and its controls, the box between them
     and the rows. */
  .roundsarea { display: grid; grid-template-columns: minmax(0, 1fr) auto; column-gap: 10px; align-items: baseline; }
  .roundsarea > .roundsbar { grid-area: 1 / 1; }
  .roundsarea > .usualbar { grid-area: 1 / 2; margin: 0 0 12px; }
  .roundsarea > .usualbox { grid-area: 2 / 1 / auto / -1; }
  .roundsarea > .board { grid-area: 3 / 1 / auto / -1; min-width: 0; }
  .usualbox { box-sizing: border-box; min-width: 0; margin: 0 0 12px; padding: 10px 12px; background: var(--moxi-bg-raised);
              border: 1px solid var(--moxi-border); border-radius: 8px; }
  .usuallead { margin: 0 0 6px; font-weight: 600; overflow-wrap: anywhere; }
  .usualfrom { margin: 6px 0 0; color: var(--moxi-text-dim); overflow-wrap: anywhere; }
  .usualbox .trow { border: 0; padding: 3px 0; }
  .usualbox .slow :is(.tname, .ttook) { font-weight: 600; }
  .usualbox .ttook { white-space: normal; min-width: 0; overflow-wrap: anywhere; }
  .usualbox .tscale { flex: 0 1 45%; }

  /* Under the path: the round's bar, then the lines of builds still with their builder,
     then each build's time. */
  .door > .tround { order: 1; }
  .door > .path-usual { order: 2; }
  .door > .teach { order: 3; }
  .tround, .teach { box-sizing: border-box; min-width: 0; max-width: var(--row-room, 100%); position: sticky; left: 0;
                    padding: 0 12px; }
  .tround { padding-top: 10px; border-block-start: 1px solid var(--moxi-border); }
  .teach { padding-top: 6px; }
  .tline { display: flex; align-items: center; gap: 12px; min-width: 0; }
  .tscale { flex: 1 1 0; min-width: 0; max-width: 640px; display: flex; align-items: center; height: 16px; }
  .ttrack { position: relative; display: block; box-sizing: border-box; height: 12px; width: var(--share, 100%);
            min-width: 4px; border-radius: 3px; background: var(--moxi-border); }
  .tpart { position: absolute; top: 0; bottom: 0; left: var(--start, 0%); width: var(--share, 0%); }
  .tpart[data-part="quiet"] { box-sizing: border-box; background: var(--moxi-bg);
                               border: 1px dashed var(--moxi-border-strong); }
  .tpart.mark, .ttrack.mark { background: var(--moxi-text); }
  .tpart.mark { top: -2px; bottom: -2px; min-width: 2px; border-radius: 2px; border-style: none; }
  .ttook { flex: none; white-space: nowrap; }
  .tlongest { margin: 3px 0 0; color: var(--moxi-text-dim); overflow-wrap: anywhere; }
  .tlongest b { color: var(--moxi-text); }
  .tlist { list-style: none; margin: 6px 0 0; padding: 0; }
  .trow { display: grid; grid-template-columns: minmax(0, 210px) minmax(0, 1fr); gap: 0 20px; align-items: start;
          padding: 6px 0; border-block-start: 1px solid var(--moxi-border); }
  .tname { min-width: 0; overflow-wrap: anywhere; }
  .tbody { min-width: 0; }
  @media (forced-colors: active) {
    /* Backgrounds go in forced colours, so borders in the text colour draw the bars. */
    .ttrack { border: 1px solid; }
    .ttrack.mark { border-width: 6px; }
    .tpart.mark { box-sizing: border-box; border: solid; border-width: 8px 1px; }
  }
  .phone .roundsarea { display: block; }
  .phone .trow { grid-template-columns: minmax(0, 1fr); gap: 2px; }
  .phone .usualbox .tscale { flex-basis: 35%; }
`;
