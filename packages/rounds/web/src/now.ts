// Right now, drawn: the three lists at the top of the Rounds page, under its header. Each
// card waiting on the operator has the amber diamond before its words, and `Go through in
// order` beside that list's heading is the page's primary button (what waits on the
// operator, what is stuck, what is running), then the sentence on the builds waiting
// their turn. The page hands in what a click does; the words come from now-model.ts.

import { css, html, nothing, type TemplateResult } from "lit";
import { ref } from "lit/directives/ref.js";

import type { Board, Doing, Job } from "./feed.ts";
import { itemsOf, type Lengths, type Motion, slugOf, WALK_BUTTON } from "./model.ts";
import {
  ALSO_JOB, type Ask, askButton, asksOf, ASKS_HEAD, holderWords, holdsLine, NO_ASKS, NO_RUNNING, NO_STUCK,
  NOBODY_ON_IT, nowCounts, type NowCounts, RUNNING_HEAD, RUNNING_MEANS, RUNNING_WIDE, runningOf, SHOWN, STILL_READING,
  STUCK_HEAD, stuckOf, stuckSentence, stepWords, turnsOf, turnWords, buildName,
} from "./now-model.ts";

/** What the page gives the lists: what a click does, and what it knows of sessions. */
export interface NowHands {
  lengths: Lengths;
  /** On the phone: asks have no button and `Answer these at your desk.` stands under them. */
  phone: boolean;
  atDesk: string;
  /** A partial board can show its asks before it has finished counting. */
  reading: boolean;
  /** The card and button whose record is open, if any. */
  openCard: { key: string; control: "open" | "job" } | null;
  /** The lists unfolded past their first five. */
  unfolded: ReadonlySet<string>;
  showTurns: boolean;
  onAsk(ask: Ask, key: string): void;
  onWalk(): void;
  onStuck(one: Doing, key: string): void;
  onJob(job: Job, key: string): void;
  onRound(round: string): void;
  onUnfold(list: string): void;
  onTurns(): void;
  /** The Sessions page route of the session working on a build or design, if known. */
  sessionOf(one: Doing): { route: string; title: string } | null;
  onSession(route: string): void;
  /** Whether the worker's session works now, where the turns module reads it. */
  motionOf(one: Doing): Motion;
}

export const NOW_STYLES = css`
  .now { display: grid; grid-template-columns: minmax(0, 1.1fr) minmax(0, 1fr) minmax(0, 1.3fr); gap: 28px;
         align-items: start; margin-bottom: 24px; }
  .now.wide { grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); }
  .now.wide .running { grid-column: 1 / -1; }
  .now.wide .runbox { columns: 400px; column-gap: 28px; }
  .now.phone { grid-template-columns: minmax(0, 1fr); gap: 18px; }
  .now.phone .runbox { columns: auto; }
  .nowlist { min-width: 0; }
  .nowhead { display: flex; align-items: baseline; gap: 10px; margin-bottom: 10px; flex-wrap: wrap; }
  .nowhead .n { font-size: 26px; font-weight: 600; line-height: 1; }
  .nowhead .words { font-size: 16px; font-weight: 600; }
  .nowhead .walk { margin-left: auto; }
  .nowcard { display: flex; align-items: flex-start; gap: 10px; border-radius: var(--moxi-radius-lg); padding: 10px 14px;
             margin-bottom: 8px; border: 1px solid var(--moxi-border); background: var(--moxi-bg-raised); }
  .nowcard.ask { background: var(--moxi-state-yours-soft); border-color: var(--moxi-state-yours); }
  .nowcard.stuck { border: 2px solid var(--moxi-state-failed); }
  .nowcard[data-open] { box-shadow: 0 0 0 2px var(--moxi-accent); }
  .nowcard .grow { flex: 1; min-width: 0; overflow-wrap: anywhere; display: flex; flex-direction: column; gap: 3px; }
  .nowcard .btn { flex: none; }
  .asktext { font-weight: 600; }
  /* The amber diamond before an ask's words, level with their first line. */
  .nowcard > .diamond { flex: none; margin-top: 4px; }
  .runbox { border: 1px solid var(--moxi-border-strong); border-radius: var(--moxi-radius-lg); background: var(--moxi-bg-raised);
            padding: 4px 14px; }
  .nowrow { display: flex; align-items: baseline; gap: 10px; padding: 8px 0; break-inside: avoid;
            border-bottom: 1px solid var(--moxi-border); }
  /* The last row of each column, not only the last row of the list: in two columns the
     left column's last row is not the element's last child. */
  .nowrow.colend { border-bottom: 0; }
  .nowrow .who { flex: 1; min-width: 0; overflow-wrap: anywhere; display: flex; flex-wrap: wrap; column-gap: 12px; }
  .nowrow .stepw { max-width: 65%; overflow-wrap: anywhere; text-align: right; }
  .phone .nowrow { flex-wrap: wrap; }
  .phone .nowrow .who { flex-direction: column; }
  .nowempty, .nowreading { margin: 4px 0; }
  .turns { border-top: 1px solid var(--moxi-border); padding-top: 12px; margin-bottom: 24px;
           overflow-wrap: anywhere; }
  .turns .turnrow { margin: 4px 0; }
  .foldnow { margin: 2px 0 8px; }
`;

/** Drops the divider under the last row of each column. One column marks only the last row. */
function markColumnEnds(box: HTMLElement): void {
  const rows = [...box.querySelectorAll<HTMLElement>(":scope > .nowrow")];
  rows.forEach((row) => row.classList.remove("colend"));
  rows.forEach((row, at) => {
    const next = rows[at + 1];
    if (!next || next.offsetTop < row.offsetTop) row.classList.add("colend");
  });
}

const columnEnds = new WeakMap<HTMLElement, ResizeObserver>();

/** Marks column ends once the columns have a width, and again when that width changes. */
function watchColumns(el: Element | undefined): void {
  if (!(el instanceof HTMLElement)) return;
  markColumnEnds(el);
  if (columnEnds.has(el)) return;
  const observer = new ResizeObserver(() => markColumnEnds(el));
  observer.observe(el);
  columnEnds.set(el, observer);
  requestAnimationFrame(() => markColumnEnds(el));
}

const showAll = (list: string, n: number, hands: NowHands): TemplateResult | typeof nothing =>
  n > SHOWN && !hands.unfolded.has(list)
    ? html`<button type="button" class="link foldnow" data-show-all=${list} @click=${() => hands.onUnfold(list)}>Show all ${n}</button>`
    : nothing;

const shown = <T>(list: string, items: readonly T[], hands: NowHands): readonly T[] =>
  hands.unfolded.has(list) ? items : items.slice(0, SHOWN);

/** A list's heading: its number and words, or `still reading` until the number is known. */
function head(n: number | null, words: string, title: string | null = null,
              extra: TemplateResult | typeof nothing = nothing): TemplateResult {
  return html`<h2 class="nowhead" title=${title ?? nothing}>${n === null
    ? html`<span class="words">${words}</span><span class="dim nowreading" data-reading>${STILL_READING}</span>`
    : html`<span class="n">${n}</span><span class="words">${words}</span>`}${extra}</h2>`;
}

export const askKey = (ask: Pick<Ask, "kind" | "holder" | "id">): string => `ask:${ask.kind}:${ask.holder}:${ask.id}`;
export const doingKey = (one: Pick<Doing, "round" | "stage">): string => `doing:${one.round}:${one.stage ?? ""}`;

function asksView(board: Board, counts: NowCounts, hands: NowHands): TemplateResult {
  const asks = asksOf(board);
  const count = counts.asks;
  const walk = !hands.phone && itemsOf(board).length >= 2
    ? html`<button type="button" class="walk moxi-button moxi-primary" @click=${() => hands.onWalk()}>${WALK_BUTTON}</button>`
    : nothing;
  return html`<section class="nowlist nowasks" aria-label=${ASKS_HEAD}>
    ${head(count, ASKS_HEAD, null, walk)}
    ${count === 0 ? html`<p class="dim nowempty">${NO_ASKS}</p>` : nothing}
    ${shown("asks", asks, hands).map((ask) => {
      const key = askKey(ask);
      const holds = holdsLine(ask.holds);
      const open = hands.openCard?.key === key;
      return html`<div class="nowcard ask" data-now=${key} ?data-open=${open}>
        <moxi-ui-mark plain state="yours" class="diamond"></moxi-ui-mark>
        <div class="grow"><span class="asktext">${ask.text}</span>
          <span class="dim">${holderWords(ask.holder)}</span>
          ${holds ? html`<span>${holds}</span>` : nothing}</div>
        ${hands.phone ? nothing : html`<button type="button" class="btn moxi-button" aria-expanded=${open ? "true" : "false"}
          @click=${() => hands.onAsk(ask, key)}>${askButton(ask.kind)}</button>`}
      </div>`;
    })}
    ${showAll("asks", asks.length, hands)}
    ${hands.phone && asks.length ? html`<p class="dim">${hands.atDesk}</p>` : nothing}
  </section>`;
}

/** A build's or design's name: a link to its session where one is known. */
function nameView(board: Board, one: Doing, hands: NowHands): TemplateResult {
  const name = buildName(board, one.round, one.stage);
  const session = hands.sessionOf(one);
  if (!session) return html`<span class="strong">${name}</span>`;
  return html`<a class="strong" href=${`/m/sessions/${session.route}`} title=${session.title}
    @click=${(event: Event) => { event.preventDefault(); hands.onSession(session.route); }}>${name}</a>`;
}

const roundView = (round: string, hands: NowHands): TemplateResult =>
  html`<button type="button" class="link dim" data-now-round=${round} @click=${() => hands.onRound(round)}>${slugOf(round)}</button>`;

function stuckView(board: Board, counts: NowCounts, hands: NowHands): TemplateResult {
  const stuck = board.doing === null ? null : stuckOf(board.doing);
  return html`<section class="nowlist nowstuck" aria-label=${STUCK_HEAD}>
    ${head(counts.stuck, STUCK_HEAD)}
    ${stuck !== null && stuck.length === 0 ? html`<p class="dim nowempty">${NO_STUCK}</p>` : nothing}
    ${stuck === null ? nothing : shown("stuck", stuck, hands).map((one) => {
      const key = doingKey(one);
      const job = one.stage === null ? undefined
        : board.waiting.waits.find((wait) => wait.round === one.round && wait.stage === one.stage);
      const control = hands.openCard?.key === key ? hands.openCard.control : null;
      return html`<div class="nowcard stuck" data-now=${key} ?data-open=${control !== null}>
        <div class="grow">${nameView(board, one, hands)}
          <span class="t-failed">${stuckSentence(one, hands.lengths)}</span>
          ${job ? html`<button type="button" class="link" data-also-job aria-expanded=${control === "job" ? "true" : "false"}
            @click=${() => hands.onJob(job, key)}>${ALSO_JOB}</button>`
                : nothing}
          <span>${roundView(one.round, hands)}</span></div>
        <button type="button" class="btn moxi-button" aria-expanded=${control === "open" ? "true" : "false"}
          @click=${() => hands.onStuck(one, key)}>Open</button>
      </div>`;
    })}
    ${stuck === null ? nothing : showAll("stuck", stuck.length, hands)}
  </section>`;
}

function runningView(board: Board, counts: NowCounts, hands: NowHands): TemplateResult {
  const running = board.doing === null ? null : runningOf(board.doing);
  return html`<section class="nowlist running" aria-label=${RUNNING_HEAD}>
    ${head(counts.running, RUNNING_HEAD, RUNNING_MEANS)}
    ${running !== null && running.length === 0 ? html`<p class="dim nowempty">${NO_RUNNING}</p>` : nothing}
    ${running === null || running.length === 0 ? nothing : html`<div class="runbox" ${ref(watchColumns)}>${running.map((one) => {
      const motion = hands.motionOf(one);
      return html`<div class="nowrow" data-now=${doingKey(one)}>
        <span class="who">${nameView(board, one, hands)}${roundView(one.round, hands)}</span>
        <span class="stepw">${motion === "moving" ? html`<moxi-ui-rail size="small"><moxi-ui-mark state="owed" here=""
            moving="" quiet="" label="moving"></moxi-ui-mark></moxi-ui-rail> ` : nothing}${stepWords(one)}${motion === "stalled"
          ? html`<span class="dim">, ${NOBODY_ON_IT}</span>` : nothing}</span>
      </div>`;
    })}</div>`}
  </section>`;
}

function turnsView(board: Board, hands: NowHands): TemplateResult | typeof nothing {
  if (board.doing === null) return nothing;
  const turns = turnsOf(board);
  const words = turnWords(turns);
  if (!words.waiting && !words.parked) return nothing;
  const all = [...turns.waiting, ...turns.parked];
  return html`<div class="turns" data-turns>
    <span class="strong">${words.waiting}</span>${words.waiting && words.parked ? " " : ""}${words.parked}
    <button type="button" class="link" aria-expanded=${hands.showTurns ? "true" : "false"}
      @click=${() => hands.onTurns()}>${hands.showTurns ? "Hide them" : "Show them"}</button>
    ${hands.showTurns ? all.map((one) => html`<div class="turnrow"><span class="strong">${one.name}</span>
      ${roundView(one.round, hands)} <span>${one.why}</span></div>`) : nothing}
  </div>`;
}

/** Right now: the three lists, then the sentence on the builds waiting their turn. Each
 * list's heading has its number from `nowCounts`, as the page's summary line does. With more than twelve running, the running list stands under the other two, over
 * the whole width, in columns; it is never folded. */
export function nowView(board: Board, hands: NowHands): TemplateResult {
  const running = board.doing === null ? 0 : runningOf(board.doing).length;
  const layout = hands.phone ? "phone" : running > RUNNING_WIDE ? "wide" : "";
  const counts = nowCounts(board, hands.reading);
  return html`<div class="now ${layout}" data-now-lists>
      ${asksView(board, counts, hands)}${stuckView(board, counts, hands)}${runningView(board, counts, hands)}
    </div>
    ${turnsView(board, hands)}`;
}
