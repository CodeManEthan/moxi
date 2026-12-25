// <moxi-cache-page route="...">: cache's panel, in the kit's frame. Under the shell's top
// line, from top to bottom: the title `Cache` over a line of the counts; the Watcher's box
// when the watcher is not reading or cannot list an account's sessions; the section
// `Sessions`, drawn while it has a row or the empty state, one boxed table whose groups
// `N warm` and `N cold` are heading rows over their rows, a plain mark before each state,
// and the heading row for the sessions with no clock time, which shows and hides their
// rows; the empty state in that box where the page has it; the foot, `Last reading <time>`
// and `Cache settings`; then the page's last lines, one for each read that failed.
//
// It places what the page's model (`model.ts`) returns and decides nothing about what is
// shown: a piece the model gives as null is not drawn, and every word comes from there.
// Each session is a `<moxi-ui-row layout="table">` with `toggles`, named from `/api/names`
// and never by its id; a click on its line or its chevron opens it in place, and the page keeps which rows are open across a refresh. An opened row
// shows its times to the second, its `Session` line with a `Sessions` link when sessions
// holds it, and `Copy id`; its model is asked from `/api/session` when it opens and not
// before.
//
// It reads `/api/clocks`, then follows the topic `clocks`, and reads the route again when
// its tab is shown; it counts each second on the server's clock, so a row turns cold at
// its time with no read. It asks `/api/names` one request at a time: when it opens, when
// the set of sessions in the records changes, when its tab is shown and every 60 seconds
// while the tab is visible. A session's row waits up to 2 seconds for a names answer that
// holds it.
//
// With launcher installed it reads launcher's `/api/running` and `/api/state` when it opens
// and when its tab is shown, and at the desk follows their topics `running` and `sessions`:
// a row a running launch holds is named and placed by the launch, carries its keep-warm
// case, the loud row first; its opened row has the `Keep warm` line and the effort. With
// usage installed it reads usage's `/api/session` for each
// timed session (again when its last request moves, when the tab is shown and every 60
// seconds) and `/api/prices` for their models: line two says what going cold costs, and the
// opened row has the `If cold` line and its `Usage` link. A module that is not installed,
// or whose read fails, gives nothing, and the page reads as without it.

import { css, html, LitElement, nothing } from "lit";
import { ifDefined } from "lit/directives/if-defined.js";
import { repeat } from "lit/directives/repeat.js";
import { api, gateway, installed, kitStyles, navigate, subscribe, times } from "/m/ui/client.js";

import { UsageReads } from "./cost.ts";
import { Feed } from "./feed.ts";
import {
  OtherRead, parseKeepWarms, parseLaunched, RUNNING_PATH, RUNNING_TOPIC, STATE_PATH, STATE_TOPIC,
} from "./launched.ts";
import type { KeepWarms, Launched } from "./launched.ts";
import {
  Arrivals, COPIED, COPIED_MS, COPY, COPY_ID, commandParts, countsOf, factText, keep, keyOf, ModelReads, NAMES_EVERY_MS,
  NamesFeed, namesBy, openedModel, pageModel, parsePageClocks, rowMark, SESSION_LABEL, SESSIONS_LINK, sessionPath,
  sessionsShown, SETTINGS_LINK, SETTINGS_ROUTE, timed, todayOf, WAITING_MS, WATCHER_LABEL,
} from "./model.ts";
import type {
  GroupModel, Kept, LastLine, Others, PageClocks, PageModel, RowModel, UntimedModel, WatcherRow,
} from "./model.ts";

const TAG = "moxi-cache-page";
const TICK_MS = 1000;

// The kit's frame: the title and its counts, the Watcher in a box of its own, and the
// sessions as one boxed table grouped warm and cold, a mark before each state, the empty
// state in that box. State colour is on the marks alone; what went wrong is said in the
// text colour, and what only informs is dim.
const STYLES = css`
  :host { display: block; min-width: 0; color: var(--moxi-text); font-family: var(--moxi-font-sans); font-size: 14px;
          line-height: 20px; }
  /* The accent is the focus ring alone, drawn only on a focused piece. */
  * { box-sizing: border-box; outline-color: var(--moxi-accent); }
  p { margin: 0; }
  button { font: inherit; color: inherit; background: none; border: 0; padding: 0; margin: 0; cursor: pointer;
           text-align: left; }
  a { color: inherit; text-decoration: none; }
  :focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: 2px; }
  code { font: 12px/18px var(--moxi-font-mono); color: var(--moxi-text); }

  .waiting { padding: 12px 2px 0; color: var(--moxi-text-dim); }

  .stop { padding: 9px 12px; }
  /* The sessions' columns: Session, State, Where, Last request, If cold. Where goes first
     under 960 px; at 720 px and under each row is a card. */
  .clocks { --moxi-row-columns: minmax(0, 1.6fr) minmax(0, 1.5fr) minmax(0, 1.3fr) minmax(0, 1.4fr) minmax(0, 1.5fr); }
  @container (max-width: 959px) {
    .clocks { --moxi-row-columns: minmax(0, 1.6fr) minmax(0, 1.5fr) minmax(0, 1.4fr) minmax(0, 1.5fr); }
    .clocks .c-where { display: none; }
  }
  .clocks [slot="cell"] { min-width: 0; overflow-wrap: anywhere; color: var(--moxi-text-dim); }
  .clocks .c-name { color: var(--moxi-text); }
  .clocks .c-state .moxi-state { display: inline; }
  .clocks .c-state moxi-ui-mark { margin-right: 6px; }
  .clocks .moxi-need { color: var(--moxi-text); }
  .clocks .det { margin-top: 0; }
  .clocks .moxi-group .one { flex: 1; padding: 0; color: var(--moxi-text); }
  .clocks .moxi-group .one button { color: var(--moxi-text-dim); font-weight: 400; }
  .stop .l1 { display: flex; justify-content: space-between; align-items: baseline; gap: 14px; line-height: 20px; }
  .stop .l1 b { font-weight: 600; min-width: 0; }
  .stop .l1 button { flex: none; color: var(--moxi-text); font-size: 13px; }
  .stop .l2 { display: block; font-size: 13px; line-height: 18px; color: var(--moxi-text-dim); overflow-wrap: anywhere; }

  /* A row opened in place: a label, what it says to the second, and a link at the right end. */
  .det { margin: 9px 0 3px; padding: 8px 0 0; border-top: 1px solid var(--moxi-border); font-size: 13px; line-height: 18px;
         cursor: auto; }
  .det .r { display: grid; grid-template-columns: 92px minmax(0, 1fr) auto; padding: 3px 0; align-items: baseline; }
  .det .k, .det .d { color: var(--moxi-text-dim); }
  .det .f { min-width: 0; overflow-wrap: anywhere; }
  .det .at { font-variant-numeric: tabular-nums; }
  .det .x { color: var(--moxi-text-dim); padding-left: 18px; }
  .det .foot { display: flex; flex-wrap: wrap; gap: 4px 18px; padding: 9px 0 0 92px; }
  .det .foot button { font-size: 13px; line-height: 18px; }
  .det .foot .d { color: var(--moxi-text-dim); }

  .one { display: flex; justify-content: space-between; align-items: baseline; gap: 14px; padding: 7px 0;
         color: var(--moxi-text-dim); }
  .one .t { flex: none; }

  moxi-ui-empty + .moxi-box { margin-top: var(--moxi-space-3); }

  .cfoot { display: flex; justify-content: space-between; gap: 14px; font-size: 13px; line-height: 18px;
           color: var(--moxi-text-dim); padding: 12px 2px 0; }
  .cfoot a { flex: none; }
  .last { font-size: 13px; line-height: 18px; padding: 12px 2px 0; overflow-wrap: anywhere; }
  .last.dim { color: var(--moxi-text-dim); }

  @media (max-width: 720px) {
    .cfoot { padding-top: 14px; }
  }
`;

export class CachePage extends LitElement {
  static styles = [kitStyles, STYLES];

  static properties = {
    route: { type: String },
    tick: { state: true },
  };

  route = "";
  tick = 0;
  #feed: Feed<PageClocks> | null = null;
  #names: NamesFeed | null = null;
  #arrivals = new Arrivals();
  /** The answer the rows are drawn from, and the value last taken from the feed. */
  #kept: Kept | null = null;
  #taken: PageClocks | null = null;
  /** The keys of the rows open. */
  #opened = new Set<string>();
  #models = new ModelReads((session) => api("cache", sessionPath(session)), () => this.requestUpdate());
  #untimedShown = false;
  #openedAt = 0;
  /** Which copy act reads `Copied`. */
  #copied: string | null = null;
  #stop: (() => void) | null = null;
  #timers: ReturnType<typeof setTimeout>[] = [];
  #tickTimer: ReturnType<typeof setInterval> | undefined;
  #namesTimer: ReturnType<typeof setInterval> | undefined;
  #dueTimer: ReturnType<typeof setTimeout> | undefined;
  #copyTimer: ReturnType<typeof setTimeout> | undefined;
  /** Launcher's running launches and their states, with launcher installed. */
  #launched: OtherRead<Launched> | null = null;
  #keepWarms: OtherRead<KeepWarms> | null = null;
  /** usage's facts of the timed sessions, with usage installed. */
  #usage: UsageReads | null = null;
  #stops: (() => void)[] = [];

  #shown = (): void => {
    if (document.visibilityState !== "visible") return;
    void this.#feed?.refresh();
    void this.#names?.ask();
    void this.#launched?.refresh();
    void this.#keepWarms?.refresh();
    this.#usage?.again();
  };

  connectedCallback(): void {
    super.connectedCallback();
    this.#openedAt = Date.now();
    const feed = new Feed<PageClocks>(() => api("cache", "api/clocks"), parsePageClocks, () => this.#clocksRead());
    this.#feed = feed;
    const names = new NamesFeed(() => api("cache", "api/names"), () => {
      this.#arrivals.names(names.answer);
      this.requestUpdate();
    });
    this.#names = names;
    void feed.refresh().then(() => {
      if (this.#feed === feed) this.#stop = subscribe("cache", "clocks", (data) => feed.topic(data));
    });
    void names.ask();
    this.#readOthers();
    document.addEventListener("visibilitychange", this.#shown);
    this.#tickTimer = setInterval(() => { this.tick += 1; }, TICK_MS);
    this.#namesTimer = setInterval(() => {
      if (document.visibilityState !== "visible") return;
      void this.#names?.ask();
      this.#usage?.again();
    }, NAMES_EVERY_MS);
    this.#timers.push(setTimeout(() => this.requestUpdate(), WAITING_MS));
  }

  disconnectedCallback(): void {
    super.disconnectedCallback();
    this.#feed?.close();
    this.#names?.close();
    this.#feed = this.#names = null;
    this.#stop?.();
    this.#stop = null;
    this.#launched?.close();
    this.#keepWarms?.close();
    this.#usage?.close();
    this.#launched = this.#keepWarms = null;
    this.#usage = null;
    for (const stop of this.#stops) stop();
    this.#stops = [];
    document.removeEventListener("visibilitychange", this.#shown);
    clearInterval(this.#tickTimer);
    clearInterval(this.#namesTimer);
    clearTimeout(this.#dueTimer);
    clearTimeout(this.#copyTimer);
    for (const timer of this.#timers) clearTimeout(timer);
    this.#timers = [];
  }

  /** After every change of the clocks feed: a new answer that is up sets when each new
   * session's row may be drawn, asks the names again when the set of sessions changed, and
   * forgets the open rows whose record went. */
  #clocksRead(): void {
    const feed = this.#feed;
    if (feed === null) return;
    this.#kept = keep(this.#kept, feed, feed.now());
    const value = this.#kept?.value ?? null;
    if (value !== null && value !== this.#taken) {
      this.#taken = value;
      this.#arrivals.clocks(value.clocks, Date.now());
      this.#names?.clocks(value.clocks);
      const keys = new Set(value.clocks.map(keyOf));
      for (const key of [...this.#opened]) if (!keys.has(key)) this.#closed(key);
      this.#usage?.sessions(value.clocks.filter(timed).map((row) => ({
        key: keyOf(row), harness: row.harness, session: row.session, last: row.last_request ?? null })));
    }
    this.requestUpdate();
  }

  /** Reads launcher's and usage's facts where each is installed; at the desk, follows
   * launcher's topics once its first read has come. */
  #readOthers(): void {
    const update = (): void => this.requestUpdate();
    if (installed("launcher")) {
      const launched = new OtherRead<Launched>(() => api("launcher", RUNNING_PATH), parseLaunched, update);
      const states = new OtherRead<KeepWarms>(() => api("launcher", STATE_PATH), parseKeepWarms, update);
      this.#launched = launched;
      this.#keepWarms = states;
      const desk = !gateway();
      void launched.refresh().then(() => {
        if (desk && this.#launched === launched) {
          this.#stops.push(subscribe("launcher", RUNNING_TOPIC, (data) => launched.topic(data)));
        }
      });
      void states.refresh().then(() => {
        if (desk && this.#keepWarms === states) {
          this.#stops.push(subscribe("launcher", STATE_TOPIC, (data) => states.topic(data)));
        }
      });
    }
    if (installed("usage")) this.#usage = new UsageReads((path) => api("usage", path), update);
  }

  /** What launcher and usage say, as the page's model takes it. */
  #others(): Others {
    const usage = this.#usage;
    return {
      launched: this.#launched?.value ?? null,
      keepWarms: this.#keepWarms?.value ?? null,
      usage: usage === null ? null : { facts: (key) => usage.facts(key), rates: usage.rates },
    };
  }

  // -- acts --------------------------------------------------------------------------------

  #toggle(row: RowModel): void {
    if (this.#opened.has(row.key)) this.#closed(row.key);
    else {
      this.#opened.add(row.key);
      this.#models.open(row.key, row.session);
    }
    this.requestUpdate();
  }

  #closed(key: string): void {
    this.#opened.delete(key);
    this.#models.close(key);
  }

  /** Puts `text` on the clipboard; the act named `what` then reads `Copied` for a while. */
  async #copy(what: string, text: string): Promise<void> {
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      return;
    }
    this.#copied = what;
    clearTimeout(this.#copyTimer);
    this.#copyTimer = setTimeout(() => {
      this.#copied = null;
      this.requestUpdate();
    }, COPIED_MS);
    this.requestUpdate();
  }

  #link(module: string, route: string, text: string, extra: { cls?: string; action: string }) {
    return html`<a class=${ifDefined(extra.cls)} href=${`/m/${module}/${route}`} data-action=${extra.action}
      @click=${(event: MouseEvent) => {
        if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        navigate(module, route);
      }}>${text}</a>`;
  }

  // -- drawing -----------------------------------------------------------------------------

  #model(): PageModel | null {
    const feed = this.#feed;
    const names = this.#names;
    if (feed === null || names === null) return null;
    const nowMs = Date.now();
    return pageModel({
      feed, kept: this.#kept, now: feed.now(), names: { answer: names.answer, failed: names.failed },
      arrivals: this.#arrivals, nowMs, waitedMs: nowMs - this.#openedAt, opened: this.#opened,
      untimedShown: this.#untimedShown, others: this.#others(), times,
    });
  }

  render() {
    const page = this.#model();
    if (page === null || page.state === "gone") return nothing;
    const title = html`<header class="moxi-header"><div><h1 class="moxi-title">Cache</h1>${this.#summary(page)}</div></header>`;
    if (page.state !== "up") {
      return html`<div class="moxi-page">${title}${page.waiting !== null
        ? html`<p class="waiting" data-line="waiting" role="status">${page.waiting}</p>` : nothing}${this.#last(page.last)}</div>`;
    }
    const count = page.groups.reduce((sum, group) => sum + group.count, 0) + (page.untimed?.count ?? 0);
    const table = page.groups.length > 0 || page.untimed !== null;
    return html`<div class="moxi-page">
      ${title}
      ${page.watcher !== null ? this.#watcher(page.watcher) : nothing}
      ${sessionsShown(page) ? html`<section class="moxi-section" data-part="groups" aria-labelledby="sessions-head">
        <div class="moxi-section-head"><h2 id="sessions-head"><moxi-ui-icon name="cache"></moxi-ui-icon>Sessions</h2>${
          count > 0 ? html`<span class="moxi-chip moxi-count">${count}</span>` : nothing}</div>
        ${this.#sentences(page.sentences)}${table ? html`<div class="moxi-box"><div class="moxi-table clocks" role="table"
          aria-labelledby="sessions-head"><div class="moxi-labels" role="row"><div role="columnheader">Session</div><div
          role="columnheader">State</div><div role="columnheader" class="c-where">Where</div><div role="columnheader">Last
          request</div><div role="columnheader">If cold</div><div role="columnheader"><span
          class="moxi-visually-hidden">Open</span></div></div>
          ${repeat(page.groups, (group) => group.kind, (group) => this.#group(group))}
          ${page.untimed !== null ? this.#untimed(page.untimed) : nothing}</div></div>` : nothing}
      </section>` : nothing}
      ${page.foot !== null ? html`<div class="cfoot" data-part="foot"><span data-line="reading">${page.foot.reading ?? ""}</span>${
        this.#link("ui", SETTINGS_ROUTE, SETTINGS_LINK, { action: "settings" })}</div>` : nothing}
      ${this.#last(page.last)}</div>`;
  }

  /** The summary line: the counts of the clocks answer, each number in the text colour. */
  #summary(page: PageModel) {
    const counts = page.state === "up" ? countsOf(page) : [];
    if (counts.length === 0) return nothing;
    return html`<p class="moxi-summary" data-line="summary">${counts.map((one, at) =>
      html`${at > 0 ? " · " : ""}<b>${one.n}</b> ${one.words}`)}</p>`;
  }

  #last(lines: LastLine[]) {
    return lines.map((line) => html`<p class=${line.dim ? "last dim" : "last"} data-line="last" role="status">${line.text}</p>`);
  }

  /** The empty state, in the sessions' section, in the kit's own frame: its first sentence the bold line when there are
   * two, the rest the dim one. */
  #sentences(sentences: string[]) {
    if (sentences.length === 0) return nothing;
    const [line, ...rest] = sentences.length > 1 ? sentences : [null, ...sentences];
    return html`<moxi-ui-empty data-part="empty" icon="cache" line=${ifDefined(line ?? undefined)}
      detail=${rest.join(" ")}></moxi-ui-empty>`;
  }

  #watcher(row: WatcherRow) {
    const copy = row.copy;
    return html`<section class="moxi-section" data-part="watcher" aria-labelledby="watcher-head"><div
      class="moxi-section-head"><h2 id="watcher-head"><moxi-ui-icon name="problem"></moxi-ui-icon>${WATCHER_LABEL}</h2></div>
      <div class="moxi-box"><div class="stop"><span class="l1"><b data-line="watcher">${row.what}</b>${copy !== null
        ? html`<button type="button" data-action="copy-command" @click=${() => void this.#copy("command", copy)}>${
          this.#copied === "command" ? COPIED : COPY}</button>` : nothing}</span>
        <span class="l2">${commandParts(row.line).map((part) => (part.code ? html`<code>${part.text}</code>` : part.text))}</span>
      </div></div></section>`;
  }

  /** A group of the table: its heading row, `4 warm`, then its rows. */
  #group(group: GroupModel) {
    return html`<section role="rowgroup" data-group=${group.kind}><div class="moxi-group" role="row"><div role="cell"><span
      data-line="label">${group.label}</span></div></div>${repeat(group.rows, (row) => row.key,
      (row) => this.#row(row, group.kind))}</section>`;
  }

  /** The rows with no clock time: a heading row that shows and hides them, then them. */
  #untimed(untimed: UntimedModel) {
    return html`<section role="rowgroup" data-part="untimed"><div class="moxi-group" role="row"><div role="cell"><div
      class="one" data-line="untimed"><span>${untimed.line}</span><button type="button" class="t moxi-button moxi-quiet moxi-small"
        data-action="untimed" aria-expanded=${this.#untimedShown ? "true" : "false"}
        @click=${() => { this.#untimedShown = !this.#untimedShown; this.requestUpdate(); }}>${untimed.act}</button></div></div>
      </div>${repeat(untimed.rows, (row) => row.key, (row) => this.#row(row, "untimed"))}</section>`;
  }

  // A row of the table. Its words also stay on the row's own attributes (`where`, `fact`,
  // `lead`, `rest`, `tail` and their weights), which the table form draws nothing of, so what the page worked
  // out for a row can be read off the row itself.
  #row(row: RowModel, kind: "warm" | "cold" | "untimed") {
    const toggle = (): void => this.#toggle(row);
    const request = row.request;
    const mark = rowMark(kind, row);
    return html`<moxi-ui-row layout="table" toggles data-key=${row.key} data-request=${ifDefined(request ?? undefined)}
        name=${row.name} where=${ifDefined(row.where ?? undefined)} fact=${factText(row)} ?fact-heavy=${row.factHeavy}
        lead=${ifDefined(row.lead ?? undefined)} ?lead-heavy=${row.lead !== null} rest=${ifDefined(row.rest ?? undefined)}
        tail=${ifDefined(row.tail ?? undefined)} ?open=${row.open} @moxi-row-toggle=${toggle}>
      <div slot="cell" role="cell" class="c-name"><span class=${mark.need ? "moxi-need" : ""}>${row.name}</span></div>
      <div slot="cell" role="cell" class="c-state" data-label="State"><span class="moxi-state"><moxi-ui-mark plain
        state=${mark.state}></moxi-ui-mark><span class=${mark.need ? "moxi-need" : ""}>${factText(row)}</span></span></div>
      <div slot="cell" role="cell" class="c-where" data-label="Where">${row.where ?? ""}</div>
      <div slot="cell" role="cell" class="c-last" data-label="Last request">${row.lead !== null
        ? html`<span class="moxi-need">${row.lead}</span>` : row.rest ?? ""}</div>
      <div slot="cell" role="cell" class="c-cost" data-label="If cold">${row.tail ?? ""}</div>
      ${row.open ? this.opened(row) : nothing}
    </moxi-ui-row>`;
  }

  /** What an opened row shows under its lines: `Last request`, `Goes cold` or `Went
   * cold`, `Read` for a record that is old, the `Session` line and `Copy id`. */
  protected opened(row: RowModel): unknown {
    const kept = this.#kept;
    const now = this.#feed?.now() ?? null;
    const record = kept?.value.clocks.find((one) => keyOf(one) === row.key);
    if (kept === null || now === null || record === undefined) return nothing;
    const answer = this.#names?.answer ?? null;
    const view = openedModel(record, now, namesBy(answer), answer?.home ?? null, this.#models.get(row.key),
                             todayOf(kept, answer), times, this.#others());
    const copied = `id ${row.key}`;
    return html`<div class="det" data-part="opened">
      ${view.lines.map((line) => html`<div class="r" data-line=${line.label}><span class="k">${line.label}</span><span
        class="f"><span class="at">${line.value}</span>${line.after !== undefined ? html` <span class="d">${line.after}</span>`
        : nothing}${line.tails.map((tail) => html` <span class="d">· ${tail}</span>`)}</span>${line.link !== undefined
        ? this.#link(line.link.module, line.link.route, line.link.text, { cls: "x", action: line.link.module })
        : html`<span></span>`}</div>`)}
      <div class="r" data-line="session"><span class="k">${SESSION_LABEL}</span><span class="f">${view.session.map((part, at) =>
        html`${at > 0 ? " " : ""}<span class=${part.dim ? "d" : ""}>${at > 0 ? "· " : ""}${part.text}</span>`)}</span>${
        view.sessions !== null ? this.#link("sessions", view.sessions, SESSIONS_LINK, { cls: "x", action: "sessions" })
          : html`<span></span>`}</div>
      <div class="foot"><button type="button" class="d" data-action="copy-id"
        @click=${() => void this.#copy(copied, view.copy)}>${this.#copied === copied ? COPIED : COPY_ID}</button></div>
    </div>`;
  }

  /** Draws the page again when the next row still waiting for its name is due. */
  protected updated(changed: Map<PropertyKey, unknown>): void {
    super.updated(changed);
    clearTimeout(this.#dueTimer);
    const due = this.#arrivals.due(Date.now());
    if (due !== null) this.#dueTimer = setTimeout(() => this.requestUpdate(), due + 1);
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, CachePage);
