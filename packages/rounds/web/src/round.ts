// <moxi-rounds-round round="<project>/<slug>" stage="B1">: one round as rounds' page
// draws it, the block another module's page places with `place(host, "rounds", "round",
// attrs)`. It draws the round's lines with the page's own drawing (`lines.ts`): the round
// line and a line per build in flight, each its stage cell, its rail and its phrase; then
// the round's open questions; then the step opened, its facts as the page's record gives
// them with `Next` folded under them; and `Open on the Rounds page`. Placed with a stage,
// it shows that stage's line and opens the step that line is at.
//
// A mark opens its step under the lines, and pressing it again closes it. At 720 px and
// under the lines are one vertical rail of the round's own steps and its builds' steps,
// as the page's sheet draws it. It only reads: answering is the `answers` block's.
//
// It reads `/api/rounds`, then follows the topic `rounds`, and reads the route again when
// its tab is shown again. The opened step's record is read from `/api/record` when it
// opens, and again when its round's `rev` changes. It reads its attributes once, when it
// connects: a host that wants another round places a new block.

import { css, html, LitElement, nothing } from "lit";
import type { TemplateResult } from "lit";
import { api, duration, navigate, subscribe, times } from "/m/ui/client.js";

import { Feed, parseBoard, readRecord } from "./feed.ts";
import type { Board, RecordRead, Round } from "./feed.ts";
import { attributes, BoardFit, labelsRow, LINE_STYLES, phraseView, roundLines } from "./lines.ts";
import type { LineHost } from "./lines.ts";
import {
  addressRoute, CANT_READ, markKey, parseMarkKey, PHONE_PX, READING, recordQuery, sheetMarks,
  stageLanded, stepCell, stepHead, stepSections, usageSection,
} from "./model.ts";
import type { Context, Section } from "./model.ts";
import {
  CANT_READ_ROUND, firstOpened, foldFor, holdsOpened, nextApart, NO_ROUND, notOpenWords, OPEN_ON_PAGE,
  QUESTIONS_HEAD, questionLines,
} from "./round-model.ts";
import type { Opened } from "./round-model.ts";

const TAG = "moxi-rounds-round";
const MODULE = "rounds";

const STYLES = [LINE_STYLES, css`
  :host { display: block; min-width: 0; font: var(--moxi-font-size, 13px) var(--moxi-font-sans); color: var(--moxi-text);
          --moxi-rail-cell: 56px; --moxi-rail-label: 132px; }
  * { box-sizing: border-box; }
  button { font: inherit; color: inherit; }
  .link { background: none; border: 0; padding: 0; cursor: pointer; text-align: left; }
  .link:hover { text-decoration: underline; }
  :focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: 2px; }
  .dim { color: var(--moxi-text-dim); }
  .mono { font-family: var(--moxi-font-mono); font-size: 12px; }
  .strong { font-weight: 600; }
  .t-done { color: var(--moxi-state-done); }
  .t-failed { color: var(--moxi-state-failed); font-weight: 600; }
  .t-dim { color: var(--moxi-text-dim); }
  .t-strong { font-weight: 600; }
  .stale { opacity: 0.55; }
  .round { display: flex; flex-direction: column; gap: 8px; min-width: 0; }
  .head { display: flex; flex-wrap: wrap; gap: 4px 10px; align-items: baseline; }
  .head .slug { font-size: 15px; font-weight: 600; }
  .head .about { flex-basis: 100%; color: var(--moxi-text-dim); overflow-wrap: anywhere; }
  .grouphead { font-weight: 600; margin-top: 4px; }
  .grouphead .dim { font-weight: 400; margin-left: 6px; }
  .q { overflow-wrap: anywhere; }
  .opened { border-left: 2px solid var(--moxi-accent); padding-left: 10px; display: flex; flex-direction: column; gap: 8px; }
  .opened .title { font-weight: 600; }
  .sec h3 { font-size: 13px; font-weight: 600; margin: 0 0 4px; }
  .sec .row { margin: 2px 0; overflow-wrap: anywhere; }
  .well { font-family: var(--moxi-font-mono); font-size: 12px; background: var(--moxi-bg-sunken);
          border-radius: 6px; padding: 7px 10px; margin-top: 4px; overflow-wrap: anywhere; }
  .foldbtn { background: none; border: 0; padding: 0; cursor: pointer; text-decoration: underline;
             color: var(--moxi-text-dim); text-align: left; }
  a { color: var(--moxi-accent); }
  .vertical { --moxi-rail-cell: 40px; }
`];

export class RoundsRound extends LitElement {
  static styles = STYLES;

  #name = "";
  #stage: string | null = null;
  #feed: Feed<Board> | null = null;
  #stop: (() => void) | null = null;
  #opened: Opened | null = null;
  /** Whether the step the stage names was opened once already. */
  #firstDone = false;
  #record: { route: string; read: RecordRead | null; rev: string | null; again?: boolean } | null = null;
  #unfolded = new Set<string>();
  #nextOpen = false;
  /** The folds of the opened step's sections that were opened, by section and label. */
  #shown = new Set<string>();
  #phone = false;
  #media: MediaQueryList | null = null;
  #fit = new BoardFit();

  connectedCallback(): void {
    super.connectedCallback();
    this.#name = (this.getAttribute("round") ?? "").trim();
    this.#stage = this.getAttribute("stage") || null;
    this.#opened = null;
    this.#firstDone = false;
    this.#record = null;
    this.#media = window.matchMedia(`(max-width: ${PHONE_PX}px)`);
    this.#phone = this.#media.matches;
    this.#media.addEventListener("change", this.#onMedia);
    document.addEventListener("visibilitychange", this.#onVisible);
    if (!this.#name.includes("/")) return;
    const feed = new Feed<Board>(() => api(MODULE, "api/rounds"), parseBoard, () => this.#onValue(feed));
    this.#feed = feed;
    void feed.refresh().then(() => {
      if (this.#feed === feed) this.#stop = subscribe(MODULE, "rounds", (data) => feed.topic(data));
    });
  }

  disconnectedCallback(): void {
    super.disconnectedCallback();
    this.#feed?.close();
    this.#feed = null;
    this.#stop?.();
    this.#stop = null;
    this.#media?.removeEventListener("change", this.#onMedia);
    document.removeEventListener("visibilitychange", this.#onVisible);
    this.#fit.stop();
  }

  protected updated(): void {
    this.#fit.watch((this.renderRoot as ShadowRoot).querySelector<HTMLElement>(".board"));
  }

  #onMedia = (): void => {
    this.#phone = this.#media?.matches ?? false;
    this.requestUpdate();
  };

  #onVisible = (): void => {
    if (document.visibilityState === "visible") void this.#feed?.refresh();
  };

  #round(value: Board): Round | null {
    return value.rounds.find((one) => one.name === this.#name) ?? null;
  }

  #onValue(feed: Feed<Board>): void {
    const value = feed.value;
    const round = value ? this.#round(value) : null;
    if (value && round && !this.#firstDone) {
      this.#firstDone = true;
      const fold = foldFor(round, this.#stage);
      if (fold) this.#unfolded.add(fold);
      const first = firstOpened(round, value.columns, this.#stage);
      if (first) this.#openStep(first);
    } else if (round && this.#opened && this.#record
               && (this.#record.rev !== round.rev || (this.#record.again && feed.reading === null))) {
      void this.#readRecord();
    }
    this.requestUpdate();
  }

  #openStep(opened: Opened | null): void {
    this.#opened = opened;
    this.#nextOpen = false;
    this.#shown.clear();
    this.#record = null;
    if (opened) void this.#readRecord();
    this.requestUpdate();
  }

  async #readRecord(): Promise<void> {
    const opened = this.#opened;
    if (opened === null) return;
    const route = recordQuery({ kind: "step", round: this.#name, column: opened.column, stage: opened.stage })!;
    const value = this.#feed?.value ?? null;
    const rev = value ? this.#round(value)?.rev ?? null : null;
    const before = this.#record?.route === route ? this.#record.read : null;
    this.#record = { route, read: before, rev };
    const read = await readRecord(() => api(MODULE, route));
    if (this.#record?.route !== route) return;
    // While the server reads its first board, what was opened stays, read again once it is whole.
    this.#record = read.kind === "reading" ? { route, read: before, rev, again: true } : { route, read, rev };
    this.requestUpdate();
  }

  #host(value: Board): LineHost {
    const columns = value.columns;
    const opened = () => this.#opened;
    return {
      unfolded: this.#unfolded, many: false, now: this.#feed?.now() ?? null, duration, usual: value.usual,
      usage: value.usual_usage, saved: value.build_usage,
      landed: { recent: value.recent, landed_usage: value.landed_usage },
      flip: (key) => {
        if (this.#unfolded.has(key)) this.#unfolded.delete(key);
        else this.#unfolded.add(key);
        this.requestUpdate();
      },
      isOpenLine: (round, line) => holdsOpened(round, columns, round.lines.indexOf(line), opened()),
      openKey: (round, line) => {
        const now = opened();
        return now && holdsOpened(round, columns, round.lines.indexOf(line), now) ? markKey(now.column, now.stage) : null;
      },
      onMark: (event) => {
        const key = (event as CustomEvent<{ key: string | null }>).detail?.key;
        if (!key) return;
        const step = parseMarkKey(key);
        const now = opened();
        this.#openStep(now && now.column === step.column && now.stage === step.stage ? null : step);
      },
      isCardOpen: () => false,
      onCard: () => this.#toPage(),
      onSession: () => this.#toPage(),
      roundSession: () => null,
      motion: () => null,
      hasSessions: false,
    };
  }

  #toPage(): void {
    navigate(MODULE, addressRoute({ kind: "round", round: this.#name }));
  }

  #ctx(value: Board): Context {
    return { today: value.today, home: value.home, now: this.#feed?.now() ?? null, clock: times, times, duration };
  }

  render(): TemplateResult | typeof nothing {
    if (!this.#name.includes("/")) return html`<p class="dim" data-line="refused">${NO_ROUND}</p>`;
    const feed = this.#feed;
    if (!feed || feed.gone) return nothing;
    const value = feed.value;
    if (value === null) {
      return feed.failure ? html`<p>${CANT_READ}</p><p class="dim">${feed.failure.why}</p>`
                          : html`<p class="dim">${READING}</p>`;
    }
    if (value.state === "error") return html`<p>${CANT_READ}</p><p class="dim">${value.detail ?? ""}</p>`;
    const round = this.#round(value);
    const link = html`<a href=${`/m/rounds/${addressRoute({ kind: "round", round: this.#name })}`} data-action="page"
      @click=${(event: Event) => { event.preventDefault(); this.#toPage(); }}>${OPEN_ON_PAGE}</a>`;
    if (round === null) {
      const unreadable = value.unreadable.some((one) => one.name === this.#name);
      return html`<section class="round" data-round=${this.#name}>
        <p class="dim" data-line="not-open">${unreadable ? CANT_READ_ROUND : notOpenWords(value, this.#name, times)}</p>
        <div>${link}</div></section>`;
    }
    const questions = questionLines(value, round.name);
    return html`<section class="round ${feed.failure ? "stale" : ""}" data-round=${round.name}>
      <div class="head"><span class="slug">${round.slug}</span><span class="dim">${round.project}</span>
        ${round.description ? html`<span class="about">${round.description}</span>` : nothing}</div>
      ${this.#phone ? this.#vertical(round, value) : html`<div class="board"><div class="inner">
        ${labelsRow(value.columns)}${roundLines(round, value.columns, this.#host(value))}</div></div>`}
      ${questions.length ? html`<div class="grouphead" data-part="questions">${QUESTIONS_HEAD}<span class="dim">${questions.length}</span></div>
        ${questions.map((one) => html`<div class="q"><span class="strong">${one.id}</span> ${one.text}
          ${one.holds ? html`<span class="dim">${one.holds}</span>` : nothing}</div>`)}` : nothing}
      ${this.#openedView(value)}
      <div>${link}</div>
    </section>`;
  }

  /** At phone width: the round's phrase and one vertical rail, as the page's sheet. */
  #vertical(round: Round, value: Board): TemplateResult {
    return html`<div>${phraseView(round.phrase)}</div>
      <moxi-ui-rail vertical class="vertical" @moxi-rail-mark=${(event: Event) => this.#host(value).onMark(event, round)}>
        ${sheetMarks(round, value.columns, { now: this.#feed?.now() ?? null, duration }).map((mark) => html`<moxi-ui-mark ${attributes(mark.attributes)}></moxi-ui-mark>`)}
      </moxi-ui-rail>`;
  }

  #openedView(value: Board): TemplateResult | typeof nothing {
    const opened = this.#opened;
    if (opened === null) return nothing;
    const read = this.#record?.read ?? null;
    if (read === null || read.kind === "reading") return html`<div class="opened"><p class="dim">${READING}</p></div>`;
    if (read.kind === "failed") return html`<div class="opened"><p class="dim">${read.failure.why}</p></div>`;
    if (read.kind === "gone") return html`<div class="opened"><p class="dim">${notOpenWords(value, this.#name, times)}</p></div>`;
    const head = stepHead(read.record, null);
    const cell = stepCell(value, { round: this.#name, column: opened.column, stage: opened.stage });
    const { rest, next } = nextApart(stepSections(read.record, this.#ctx(value), cell));
    const landed = stageLanded(value, this.#name, opened.stage);
    return html`<div class="opened" data-part="opened" data-step=${markKey(opened.column, opened.stage)}>
      <div><div class="title">${head.title}</div><div class="dim">${head.sub}</div></div>
      ${rest.map((one) => this.#section(one))}
      ${landed ? this.#section(usageSection(opened.stage, landed)) : nothing}
      ${next ? html`<button type="button" class="foldbtn" data-action="next" aria-expanded=${this.#nextOpen ? "true" : "false"}
          @click=${() => { this.#nextOpen = !this.#nextOpen; this.requestUpdate(); }}>${this.#nextOpen ? "▾" : "▸"} ${next.head}</button>
        ${this.#nextOpen ? this.#section({ ...next, head: null }) : nothing}` : nothing}
    </div>`;
  }

  #section(one: Section): TemplateResult {
    const row = (pieces: Section["rows"][number]) => html`<div class="row">${pieces.map(
      (piece) => html`<span class="${piece.mono ? "mono" : ""} ${piece.tone ? `t-${piece.tone}` : ""}">${piece.text}</span> `)}</div>`;
    return html`<div class="sec">${one.head ? html`<h3>${one.head}</h3>` : nothing}
      ${one.rows.map(row)}
      ${one.folds.map((fold) => this.#shown.has(`${one.head}|${fold.label}`) ? fold.rows.map(row)
        : html`<button type="button" class="foldbtn" @click=${() => {
            this.#shown.add(`${one.head}|${fold.label}`);
            this.requestUpdate();
          }}>${fold.label}</button> `)}
      ${one.wells.map((command) => html`<div class="well">${command}</div>`)}</div>`;
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, RoundsRound);

declare global {
  interface HTMLElementTagNameMap {
    [TAG]: RoundsRound;
  }
}
