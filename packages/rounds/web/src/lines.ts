// A round's lines, as rounds' page draws them on its board and the `round` block draws
// them for one round: the round line, a line per other build in flight, and the folds,
// each line its name, its stage cell, its rail of marks (`<moxi-ui-rail>`, from ui's
// client script) and its phrase. What is open and what each press does is the host's:
// the page opens a popover, the block opens the step under its lines. The styles that
// lay the lines out go with them: one grid for every line on the board, each line a
// `subgrid` row of it, so each column is as wide as its longest entry. Nothing is cut:
// a long name or branch takes a second line inside its line.

import { css, html, noChange, nothing } from "lit";
import type { TemplateResult } from "lit";
import { Directive, directive, PartType } from "lit/directive.js";
import type { ElementPart, PartInfo } from "lit/directive.js";

import type { Board, Cell, Column, Line, Round, UsageWords, Usual } from "./feed.ts";
import {
  foldKey, foldsOf, headingWorker, lineAge, lineBreak, linesShown, markAttributes, markKey, moreLabel, partCode,
  landedWords, phraseParts, plannedWords, savedUsage, sessionRoute, stageLanded, stageOf, stateTimes, usualWords,
} from "./model.ts";
import type { Duration, Lengths, Motion, SessionLink } from "./model.ts";
import type { PhrasePart } from "./feed.ts";

/** Sets each attribute of a map on the element it is bound to, and removes each one whose
 * value is null. */
class Attributes extends Directive {
  constructor(part: PartInfo) {
    super(part);
    if (part.type !== PartType.ELEMENT) throw new Error("attributes() binds to an element");
  }

  render(_values: Record<string, string | null>): unknown {
    return noChange;
  }

  update(part: ElementPart, [values]: [Record<string, string | null>]): unknown {
    for (const [name, value] of Object.entries(values)) {
      if (value === null) part.element.removeAttribute(name);
      else if (part.element.getAttribute(name) !== value) part.element.setAttribute(name, value);
    }
    return noChange;
  }
}
export const attributes = directive(Attributes);

/** What a host of a round's lines knows and does. */
export interface LineHost {
  /** The folds opened, by `foldKey`. */
  unfolded: ReadonlySet<string>;
  /** Opens or closes a fold. */
  flip(key: string): void;
  /** Whether the line holds what is open. */
  isOpenLine(round: Round, line: Line): boolean;
  /** The key of the mark on the line that is open, if any. */
  openKey(round: Round, line: Line): string | null;
  /** A mark on the round's rail was pressed (`moxi-rail-mark`). */
  onMark(event: Event, round: Round): void;
  /** Whether the round's card is open, for its where-it-is codes' `aria-expanded`. */
  isCardOpen(round: Round): boolean;
  /** The round card's where-it-is codes were pressed. */
  onCard(round: Round): void;
  /** Opens a route on the Sessions page. */
  onSession(route: string): void;
  /** A round's lead session, or the session that started its newest build. */
  roundSession(round: Round): SessionLink | null;
  /** The live state of this build line's current worker. */
  motion(line: Line): Motion;
  /** Whether the Sessions page is installed. */
  hasSessions: boolean;
  /** Whether the lines name their project beside the round. */
  many: boolean;
  /** The server's time now, in epoch seconds, for the lines' times; null before a read. */
  now: number | null;
  /** ui's `duration`, which words every length the lines show. */
  duration: Duration;
  /** Each repo's usual building time, as the board gives it. */
  usual: Readonly<Record<string, Usual>>;
  /** Each repo's usual usage, as the board gives it; left out where it gives none. */
  usage?: Readonly<Record<string, UsageWords>>;
  /** The range saved for each open build, by its group, as the board gives it; left out
   * where it gives none. */
  saved?: Readonly<Record<string, UsageWords>>;
  /** The recent builds and the words of each landed one, as the board gives them; left
   * out where it gives none. */
  landed?: Pick<Board, "recent" | "landed_usage">;
}

/** A rail of small marks, quiet, one per cell, each named by its state and, with
 * `lengths`, its times; a null cell draws an empty place. */
export function smallRail(cells: readonly (Cell | null)[], label: string,
                          { lengths, motion = null as Motion, position = -1 }:
                            { lengths?: Lengths; motion?: Motion; position?: number } = {}): TemplateResult {
  return html`<moxi-ui-rail size="small" aria-label=${label}>${cells.map((cell, index) => html`<moxi-ui-mark
    ${attributes(cell ? { state: cell.state, settled: cell.settled ? "" : null, quiet: "", label: stateTimes(cell, lengths),
                          moving: motion === "moving" && index === position ? "" : null,
                          stalled: motion === "stalled" && index === position ? "" : null }
                      : { state: null, settled: null, quiet: "", label: null, moving: null, stalled: null })}></moxi-ui-mark>`)}</moxi-ui-rail>`;
}

/** A name or a branch, whole: on two lines when `lineBreak` breaks it. */
export function broken(text: string): TemplateResult | string {
  const lines = lineBreak(text);
  return lines.length === 1 ? text : html`<span class="two">${lines.map((one) => html`<span>${one}</span>`)}</span>`;
}

/** A phrase's parts, every one: each its code, space apart, in its weight, with its
 * words as its hover title and its accessible name. */
export function phraseView(phrase: readonly PhrasePart[], { roundLine = true } = {}): TemplateResult {
  return html`${phraseParts(phrase, { roundLine }).map((part, i) => html`${i ? " " : ""}<span
    class="code w-${part.weight}" role="img" title=${part.text} aria-label=${part.text}>${partCode(part)}</span>`)}`;
}

/** A line's stage cell, beside its rail and never on it: the stage's id and branch, and
 * on the round line the `+N` that unfolds the round's other stages. */
function stageCell(round: Round, line: Line, first: boolean, host: LineHost): TemplateResult {
  const more = first ? moreLabel(round, host.unfolded) : null;
  const route = host.hasSessions ? sessionRoute(headingWorker(line.workers)) : null;
  const stage = line.stage ? html`<span class="stage">${line.stage}</span>
    <span class="branch">${broken(line.branch ?? "")}</span>` : nothing;
  return html`<span class="stagecell">${line.stage ? route ? html`<a class="buildlink" href=${`/m/sessions/${route}`}
      title="Open the session working on this build" @click=${(event: Event) => {
        event.preventDefault(); host.onSession(route);
      }}>${stage}</a>` : html`<span class="buildplain"
        title=${host.hasSessions ? "No session seen working on this build" : nothing}>${stage}</span>` : nothing}${more ? html`<button type="button" class="more"
      aria-label=${more.label} aria-expanded=${host.unfolded.has(foldKey(round.name, "more")) ? "true" : "false"}
      @click=${() => host.flip(foldKey(round.name, "more"))}>${more.text}</button>` : nothing}</span>`;
}

/** One line's rail: a mark per column and nothing else, so its line runs unbroken. */
function rail(round: Round, line: Line, at: number, columns: readonly Column[], host: LineHost): TemplateResult {
  const openKey = host.openKey(round, line);
  const motion = host.motion(line);
  return html`<moxi-ui-rail data-round=${round.name} data-line=${at}
      @moxi-rail-mark=${(event: Event) => host.onMark(event, round)}>${columns.map((column, i) => {
    const stage = stageOf(column, line);
    const cell = line.cells[i] ?? null;
    const key = markKey(column.id, stage);
    return html`<moxi-ui-mark ${attributes(
      markAttributes(column, stage, round.slug, cell, {
        open: key === openKey, lengths: { now: host.now, duration: host.duration },
        motion: stage !== null && cell?.here && cell.state === "owed" ? motion : null,
      }))}></moxi-ui-mark>`;
  })}</moxi-ui-rail>`;
}

/** The column labels over the lines. */
export function labelsRow(columns: readonly Column[]): TemplateResult {
  return html`<div class="labels" aria-hidden="true"><span class="name">round</span><span class="stagecell">stage</span>
    <span class="cols">${columns.map((column) => html`<span class="col">${column.label}</span>`)}</span>
    <span class="phrase">where it is</span><span class="age"></span></div>`;
}

/** A round's lines: the round line, each other line shown, and the folds, each fold's
 * lines drawn under its own line, so the fold still shows, opened; all in one box, so
 * the round's extent reads at a glance. Under a line with an open build go its words
 * (`usualWords`), with the range of usage saved for it, under the line of a stage whose
 * newest build landed how that build held against its range (`landedWords`), in place of
 * that range, and under the line of a stage not yet commissioned its repo's usual time
 * and usage (`plannedWords`), plain text in reading order, from the stage column to the
 * box's edge. */
export function roundLines(round: Round, columns: readonly Column[], host: LineHost): TemplateResult {
  const shown = linesShown(round, host.unfolded);
  const folds = foldsOf(round, columns);
  const drawn = (line: Line): TemplateResult => {
    const at = round.lines.indexOf(line);
    const first = at === 0;
    const lengths = { now: host.now, duration: host.duration };
    const age = lineAge(round, line, columns, lengths);
    const landed = host.landed && !line.building ? stageLanded(host.landed, round.name, line.stage) : null;
    const usual = usualWords(line, host.usual, columns, lengths,
                             savedUsage({ build_usage: host.saved }, round.name, line.stage))
      ?? (landed ? landedWords(line.stage, landed) : null)
      ?? plannedWords(line, host.usual, host.usage, columns, lengths);
    const lead = first ? host.roundSession(round) : null;
    return html`<div class="line ${host.isOpenLine(round, line) ? "open" : ""}">
      <span class="name">${first ? html`${lead ? html`<a class="link" href=${`/m/sessions/${lead.route}`}
          title=${lead.title} @click=${(event: Event) => { event.preventDefault(); host.onSession(lead.route); }}
          >${broken(round.slug)}</a>` : broken(round.slug)}${host.many
          ? html`<span class="project">${round.project}</span>` : nothing}` : nothing}</span>
      ${stageCell(round, line, first, host)}${rail(round, line, at, columns, host)}
      <span class="phrase">${first ? html`<button type="button" class="cardlink" data-name=${round.name}
          aria-label=${`Open ${round.slug}'s round card`} aria-expanded=${host.isCardOpen(round) ? "true" : "false"}
          @click=${() => host.onCard(round)}>${phraseView(round.phrase)}</button>`
        : phraseView(line.phrase, { roundLine: false })}</span>
      <span class="age" title=${age.title || nothing}>${age.text}</span>
    </div>${usual ? html`<div class="usual"><span class="usualin" data-usual=${line.stage ?? ""}
      title=${usual.title || nothing}>${usual.text}</span></div>` : nothing}`;
  };
  const folded = new Set(folds.map((fold) => fold.fold));
  return html`<div class="box" data-box=${round.name}>${shown.filter((line) => line.fold === null || !folded.has(line.fold))
    .map(drawn)}${folds.map((fold) => {
    const key = foldKey(round.name, fold.fold);
    const open = host.unfolded.has(key);
    return html`<div class="fold"><span class="foldin"><button type="button" aria-expanded=${open ? "true" : "false"}
        @click=${() => host.flip(key)}>${open ? "▾" : "▸"} ${fold.text}</button>
      ${smallRail(fold.cells, fold.text)}${fold.more ? html`<span class="dim">+${fold.more}</span>` : nothing}</span></div>
      ${open ? shown.filter((line) => line.fold === fold.fold).map(drawn) : nothing}`;
  })}</div>`;
}

/** Keeps a drawn board's branches whole while it can: marks the board `squeezed`, which
 * lets a branch wrap after its hyphens, only while the board's grid with every branch
 * whole is wider than the board. It looks again on each `watch` (call it after every
 * draw), whenever the board's width changes and whenever the page's fonts finish loading. */
export class BoardFit {
  #board: HTMLElement | null = null;
  #observer: ResizeObserver | null = null;
  #width = -1;

  /** Fits `board`, or forgets the board when none is drawn. */
  watch(board: HTMLElement | null): void {
    if (board !== this.#board) {
      this.stop();
      this.#board = board;
      if (board === null) return;
      // A fit inside the observer's callback would resize the board it watches, so the
      // fit waits for the next frame.
      this.#observer = new ResizeObserver(([entry]) => {
        if (entry.contentRect.width === this.#width) return;
        this.#width = entry.contentRect.width;
        requestAnimationFrame(() => this.#fit());
      });
      this.#observer.observe(board);
      void document.fonts?.ready.then(() => this.#fit());
      document.fonts?.addEventListener("loadingdone", this.#onFonts);
    }
    this.#fit();
  }

  stop(): void {
    document.fonts?.removeEventListener("loadingdone", this.#onFonts);
    this.#observer?.disconnect();
    this.#observer = null;
    this.#board = null;
    this.#width = -1;
  }

  /** A font that loads after the draw can change the grid's width and leave the board's
   * own alone, so the board fits again. */
  #onFonts = (): void => this.#fit();

  #fit(): void {
    const board = this.#board;
    const inner = board?.querySelector<HTMLElement>(".inner");
    if (!board?.isConnected || !inner) return;
    board.classList.remove("squeezed");
    inner.style.width = "min-content";
    const least = inner.getBoundingClientRect().width;
    inner.style.width = "";
    // A pixel's slack, as the board's shown width is a whole number of pixels.
    board.classList.toggle("squeezed", least + 1 > board.clientWidth);
  }
}

/** Keeps each word of a strip card's state whole: marks a row of the strip's cards
 * `under`, which puts each card's state on a line of its own under its rail, while one
 * card of the row can't hold its state's longest word beside its rail. A row's rails and
 * its words then stand at one height. It looks again on each `watch` (call it after
 * every draw), whenever the strip's width changes and whenever the page's fonts finish
 * loading. */
export class StripFit {
  #strip: HTMLElement | null = null;
  #observer: ResizeObserver | null = null;
  #width = -1;

  /** Fits `strip`, or forgets the strip when none is drawn. */
  watch(strip: HTMLElement | null): void {
    if (strip !== this.#strip) {
      this.stop();
      this.#strip = strip;
      if (strip === null) return;
      // A fit inside the observer's callback would resize the strip it watches, so the
      // fit waits for the next frame.
      this.#observer = new ResizeObserver(([entry]) => {
        if (entry.contentRect.width === this.#width) return;
        this.#width = entry.contentRect.width;
        requestAnimationFrame(() => this.#fit());
      });
      this.#observer.observe(strip);
      void document.fonts?.ready.then(() => this.#fit());
      document.fonts?.addEventListener("loadingdone", this.#onFonts);
    }
    this.#fit();
  }

  stop(): void {
    document.fonts?.removeEventListener("loadingdone", this.#onFonts);
    this.#observer?.disconnect();
    this.#observer = null;
    this.#strip = null;
    this.#width = -1;
  }

  #onFonts = (): void => this.#fit();

  #fit(): void {
    const strip = this.#strip;
    if (!strip?.isConnected) return;
    const cards = [...strip.querySelectorAll<HTMLElement>(".card")];
    for (const card of cards) card.classList.remove("under");
    // Beside its rail a state breaks only between its words, so a word too long for the
    // room left of the rail runs past the state's box.
    const rows = new Map<number, { cards: HTMLElement[]; under: boolean }>();
    for (const card of cards) {
      const on = card.querySelector<HTMLElement>(".bottom .on");
      const top = Math.round(card.offsetTop);
      const row = rows.get(top) ?? { cards: [], under: false };
      row.cards.push(card);
      // A pixel's slack, as the box's shown width is a whole number of pixels.
      row.under ||= on !== null && on.scrollWidth > on.clientWidth + 1;
      rows.set(top, row);
    }
    for (const row of rows.values()) {
      if (row.under) for (const card of row.cards) card.classList.add("under");
    }
  }
}

/** The styles of the lines, the labels over them and the board that holds them. The
 * board's grid has five columns: name, stage, rail, where it is and age. Every child of
 * the grid spans it as a `subgrid` row, so a line's cells sit in the board's columns.
 * The name, stage and where-it-is columns share the board's width: each is as wide as its
 * longest entry when they all fit, and otherwise narrower, down to its widest unbroken
 * part, its longest entries then wrapping inside their lines. The board scrolls sideways
 * only when even that is wider than it. */
export const LINE_STYLES = css`
  /* The board's rail cells are 8 px narrower than a rail's own, so the full flow's twelve columns fit
     a desk-width page and a busy board holds every branch whole there, on fonts a little wider than
     the shell's own (DejaVu Sans for Adwaita Sans). The column labels are 10 px, a size under the
     rest of the labels row, so they clear each other in those cells. A label wider than its cell,
     commission, stays centred over it and spills evenly onto both neighbours (text-align would push
     the whole spill to the right), so it clears both. */
  .board { overflow-x: auto; --board-line: 38px; --moxi-rail-cell: 48px; }
  .inner { min-width: min-content; display: grid;
           grid-template-columns: minmax(min-content, max-content) minmax(min-content, max-content) max-content
                                  minmax(min-content, max-content) minmax(max-content, 1fr); }
  .inner > * { grid-column: 1 / -1; }
  .labels, .line, .fold { display: grid; grid-template-columns: subgrid; align-items: center; }
  /* A round's box: its lines and folds, each a row of the board's grid inside it. */
  .box { box-sizing: border-box; display: grid; grid-template-columns: subgrid;
         border: 1px solid var(--moxi-border); border-radius: 6px; margin-bottom: 6px; }
  .box > * { grid-column: 1 / -1; }
  .box > :first-child { border-top-left-radius: 5px; border-top-right-radius: 5px; }
  .box > :last-child { border-bottom-left-radius: 5px; border-bottom-right-radius: 5px; }
  .labels { position: sticky; top: 0; z-index: 2; background: var(--moxi-bg); font-size: 11px;
            color: var(--moxi-text-dim); border-bottom: 1px solid var(--moxi-border); height: 26px; }
  .labels .cols { display: flex; }
  .labels .col { width: var(--moxi-rail-cell); font-size: 10px; display: flex; justify-content: center; flex: none; white-space: nowrap; }
  /* A cell's parts wrap onto a second row, each whole, when its column is narrower than
     its text: the project under the round's name, the branch under the stage id. A branch
     stays whole while the board holds its grid with every branch whole. On a board too
     narrow for that (\`BoardFit\` marks it squeezed) a branch wraps after its hyphens, so the
     stage column, the board's widest text, doesn't hold the board's least width to its
     longest branch: the board then fits whatever fonts set it, its age inside the board. */
  .stagecell { box-sizing: border-box; padding: 0 4px; display: flex; flex-wrap: wrap; gap: 0 6px;
               align-items: center; align-content: center; white-space: nowrap; }
  .board.squeezed .stagecell .branch { white-space: normal; overflow-wrap: normal; }
  .name { position: sticky; left: 0; z-index: 1; background: inherit; white-space: nowrap; padding: 0 8px 0 4px;
          align-self: stretch; display: flex; flex-wrap: wrap; column-gap: 6px; align-items: center;
          align-content: center; }
  .labels .name { background: var(--moxi-bg); }
  /* Where it is wraps between its codes, never inside one; the age takes the room left, at
     the board's right edge. The rail's last half cell already sets where it is apart. */
  .phrase { padding-left: 6px; }
  .phrase .code { white-space: nowrap; }
  .age { text-align: right; color: var(--moxi-text-dim); padding: 0 4px; white-space: nowrap; }
  /* A long name or branch on two lines: two 13 px lines inside the line's height. */
  .two { display: inline-flex; flex-direction: column; font-size: 13px; line-height: 16px; text-align: left; }
  /* A board line is at least 4 px taller than its 34 px rail, which it centres, so a line's ▼ (1 px over
     its rail) stays 5 px clear of the step words under the rail of the line above. A cell wrapped
     onto more rows than the line holds makes the line taller. */
  .line { min-height: var(--board-line); background: var(--moxi-bg); --moxi-rail-bg: var(--moxi-bg); }
  .line:hover { background: var(--moxi-bg-hover); --moxi-rail-bg: var(--moxi-bg-hover); }
  .line.open { background: var(--moxi-accent-soft); --moxi-rail-bg: var(--moxi-accent-soft); }
  .line .name button { font-size: 15px; }
  .line .project { color: var(--moxi-text-dim); }
  moxi-ui-rail { flex: none; }
  .line .stagecell { font-size: 13px; }
  .buildlink, .buildplain { display: inline-flex; flex-wrap: wrap; gap: 0 6px; align-items: center; color: inherit; }
  .buildlink { text-decoration: underline; text-decoration-color: var(--moxi-text-dim); text-underline-offset: 2px; }
  .stagecell .stage { color: var(--moxi-text-dim); }
  .cardlink { border: 0; background: none; color: inherit; font: inherit; padding: 0; cursor: pointer; text-align: left; }
  .more { background: none; border: 0; padding: 0 2px; cursor: pointer; color: var(--moxi-text-dim); }
  .w-yours { font-weight: 600; }
  .w-bad { font-weight: 600; color: var(--moxi-state-failed); }
  /* An open build's words, a small dim row under its line from the stage column on: it sizes no
     column, so the board gets no wider, and it wraps. */
  .usual { display: grid; grid-template-columns: subgrid; background: var(--moxi-bg); }
  .usualin { grid-column: 2 / -1; contain: inline-size; padding: 0 4px 4px; font-size: 12px;
             line-height: 16px; color: var(--moxi-text-dim); }
  .fold { height: 26px; }
  /* A fold's button and rail start in the stage column; it sizes no column. */
  .foldin { grid-column: 2 / -1; contain: inline-size; display: flex; align-items: center; gap: 8px; }
  .fold button { background: none; border: 0; cursor: pointer; padding: 0; white-space: nowrap; }
`;
