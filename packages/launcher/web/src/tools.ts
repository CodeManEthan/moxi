// <moxi-launcher-tools>: the desk's tool boxes on Home, in the `tools` section. One box per
// tool (a harness) that runs or starts a session, has a plan meter or a note from Home's
// facts, or a queued job only it can run: its mark and name, how many run and start, its
// meters and notes, one line per session, and a foot with its own queued jobs. The first box
// stands in the left column and the others in the right, from 960 px of the component; under
// that every box takes the full width. A harness found with no box is named in the line
// `Nothing running on`, and every other waiting or held job is counted in one line under
// them, a button that lists the first ten. The words and the order are worked out in
// `tools-model.ts`.
//
// A session's name goes where the phone's Sessions row's `Open` goes: to its transcript on
// sessions' page, else to its launch in the Launches list. A launch the box accepted in this
// browser (the window event `moxi-launcher-launched`) says `New` for ten minutes or until its
// name is pressed here; the launches are kept in `localStorage` under `moxi-launcher-new`,
// and a second tab learns them by the `storage` event.
//
// A running session's line has `Rename` beside its name: it opens a field in the name's
// place, `TITLE_MAX_CHARS` long, with the count beside it. Enter keeps the title on the
// launch's row (`POST /api/title`), and an empty one takes the name back; Escape leaves it.
// The line shows the title once the page server kept it, and until then, or when it was
// refused, the name it had with `Saving` or the refusal's words under it.
//
// It reads `/api/running`, `/api/queue` and `/api/launches` when it is first connected and
// when the document is shown again, and follows the topics `running`, `queue` and
// `launches`; it draws the times again every `TICK_MS` while the document is shown, with no
// read. Home moving it disconnects and connects it: it keeps what it read and follows the
// topics again, reading again only a route whose last read failed. It reports to Home with a
// `moxi-home-row` event: no parts and no needs, the queue's counts and a count per harness
// that runs a session as figures, and `unread` while `/api/running` or `/api/queue` can't be
// read. On the phone it reads nothing, draws nothing and reports null.

import { css, html, LitElement, nothing, unsafeCSS } from "lit";
import type { PropertyValues } from "lit";
import { repeat } from "lit/directives/repeat.js";
import { api, gateway, installed, navigate, setAddress, subscribe, times } from "/m/ui/client.js";

import { Feed, parseLaunches, parseQueue } from "./feed.ts";
import type { Launches, QueueJob, QueueJobs } from "./feed.ts";
import { go } from "./go.ts";
import { parseRunning, TITLE_MAX_CHARS } from "./running-model.ts";
import type { Place, Running } from "./running-model.ts";
import {
  deskOf, jobLines, jobsLine, KIND_COLOURS, LAUNCHED_EVENT, NEW_KEY, QUEUE_HREF, readFacts, readNew, toolsReport,
} from "./tools-model.ts";
import type { Box, Line, LineWork, NewLaunches } from "./tools-model.ts";

const TAG = "moxi-launcher-tools";
/** How often the times are drawn again while the document is shown. */
const TICK_MS = 30_000;
/** A shell path that `navigate` opens in place: `/m/<module>/<route>`. */
const SHELL_PATH = /^\/m\/([a-z0-9]+(?:-[a-z0-9]+)*)\/([^?#]*(?:#.*)?)$/;

/** Whether a click is a plain one, which the page follows in place. */
function plain(event: MouseEvent): boolean {
  return event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey;
}

/** The place a shell path names; null for any other address. */
function placeOf(href: string): Place | null {
  const found = SHELL_PATH.exec(href);
  return found === null ? null : { module: found[1] as string, route: found[2] as string };
}

/** The feeds' reads, kept apart from the drawing. */
interface Feeds {
  running: Feed<Running>;
  queue: Feed<QueueJobs>;
  launches: Feed<Launches>;
}

export class LauncherTools extends LitElement {
  static styles = css`
    :host { display: block; min-width: 0; container: tools / inline-size; color: var(--moxi-text);
            font-family: var(--moxi-font-sans); font-size: 14px; }
    * { box-sizing: border-box; }
    a { color: inherit; text-decoration: none; }
    a:hover { text-decoration: underline; }
    :focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: 2px; }
    .dim { color: var(--moxi-text-dim); }
    .said { margin: 0 0 14px; font-size: 13px; color: var(--moxi-text-dim); overflow-wrap: anywhere; }
    .said moxi-ui-mark { margin-right: 7px; }
    .grid { display: grid; grid-template-columns: minmax(0, 1fr); gap: 14px; align-items: start; }
    .col { display: flex; flex-direction: column; gap: 14px; min-width: 0; }
    @container tools (min-width: 960px) {
      .grid.two { grid-template-columns: minmax(0, 1.72fr) minmax(0, 1fr); }
    }
    .box { container: box / inline-size; min-width: 0; border: 1px solid var(--moxi-border-strong);
           border-top: 3px solid var(--edge, var(--moxi-border-strong)); border-radius: 10px;
           background: var(--moxi-bg-raised); }
    ${unsafeCSS(Object.entries(KIND_COLOURS).map(([name, colour]) => `.box[data-tool="${name}"] { --edge: var(${colour}); }`)
      .join("\n"))}
    .head { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 12px; padding: 11px 14px; }
    .title { min-width: 0; flex: 0 1 auto; }
    h2 { margin: 0; font-size: 16px; line-height: 20px; font-weight: 600; overflow-wrap: anywhere; }
    .sub { margin: 0; font-size: 13px; line-height: 18px; color: var(--moxi-text-dim); }
    .meters { display: flex; flex-direction: column; align-items: flex-end; gap: 3px; margin-left: auto; min-width: 0;
              font-size: 12.5px; }
    .head[data-wrapped] .meters { margin-left: 0; align-items: flex-start; }
    .meter { display: flex; align-items: center; gap: 8px; }
    .meter b, .note b { font-weight: 600; }
    moxi-ui-meter { --moxi-meter-width: 72px; --moxi-meter-height: 6px; }
    .note { display: flex; align-items: baseline; gap: 6px; overflow-wrap: anywhere; }
    .note moxi-ui-mark { align-self: center; }
    ul.lines { display: grid; margin: 0; padding: 0; list-style: none; column-gap: 14px;
               grid-template-columns: minmax(56px, max-content) minmax(0, 152px) minmax(82px, max-content)
                                      minmax(0, 1fr) minmax(92px, max-content); }
    ul.lines > li { display: grid; grid-column: 1 / -1; grid-template-columns: subgrid; align-items: baseline;
                    min-height: 38px; padding: 7px 14px; border-top: 1px solid var(--moxi-border); }
    .t { grid-column: 1; grid-row: 1; font-size: 13px; color: var(--moxi-text-dim); font-variant-numeric: tabular-nums;
         white-space: nowrap; }
    .n { grid-column: 2; grid-row: 1; min-width: 0; font-weight: 600; overflow-wrap: anywhere; }
    .n a { color: var(--moxi-text); }
    .n.editing { grid-column: 2 / -2; display: flex; flex-wrap: wrap; align-items: baseline; gap: 2px 10px; }
    .rename { margin-left: 8px; padding: 0 4px; border: 0; border-radius: 4px; background: none; font: inherit;
              font-size: 12px; font-weight: 400; color: var(--moxi-accent); cursor: pointer; opacity: 0; }
    li:hover .rename, li:focus-within .rename, .rename:focus-visible { opacity: 1; }
    @media (hover: none) { .rename { opacity: 1; } }
    .rename:disabled { cursor: default; color: var(--moxi-text-dim); }
    .saved { display: block; font-size: 12px; font-weight: 400; line-height: 16px; }
    .saved.problem { color: var(--moxi-state-failed); }
    .title-field { flex: 1 1 18ch; min-width: 0; max-width: 100%; box-sizing: border-box; padding: 3px 7px;
                   border: 1px solid var(--moxi-border-strong); border-radius: 6px; background: var(--moxi-bg);
                   color: var(--moxi-text); font: inherit; font-weight: 600; }
    .count { font-size: 12px; font-weight: 400; white-space: nowrap; }
    .new { display: inline-block; margin-left: 8px; padding: 0 8px; border: 1px solid var(--moxi-accent);
           border-radius: 99px; color: var(--moxi-accent); font-size: 12px; line-height: 18px; font-weight: 600; }
    .c { grid-column: 3; grid-row: 1; justify-self: end; text-align: right; font-size: 13px; color: var(--moxi-text-dim);
         white-space: nowrap; }
    .c.past { color: var(--moxi-text); font-weight: 600; }
    .c.past moxi-ui-icon { color: var(--moxi-state-failed); margin-right: 4px; vertical-align: -2px; }
    .w { grid-column: 4; grid-row: 1; min-width: 0; font-size: 13px; overflow-wrap: anywhere; }
    .w a.work, .w span.work { color: var(--moxi-accent); font-weight: 600; }
    .w .x40 { display: none; }
    .s { grid-column: 5; grid-row: 1; white-space: nowrap; }
    .s moxi-ui-mark { margin-right: 7px; }
    .s.heavy { font-weight: 600; }
    .vh { position: absolute; width: 1px; height: 1px; margin: -1px; padding: 0; border: 0; overflow: hidden;
          clip-path: inset(50%); white-space: nowrap; }
    @container box (max-width: 619.98px) {
      ul.lines { column-gap: 12px;
                 grid-template-columns: minmax(56px, max-content) minmax(0, 1fr) minmax(0, max-content)
                                        minmax(92px, max-content); }
      ul.lines > li { row-gap: 2px; }
      .s { grid-column: 4; grid-row: 1; }
      .w { grid-column: 2 / -1; grid-row: 2; }
      .w .x60 { display: none; }
      .w .x40 { display: inline; }
    }
    @container box (max-width: 379.98px) {
      ul.lines { grid-template-columns: minmax(56px, max-content) minmax(0, 1fr) minmax(0, max-content); }
      .s { grid-column: 2 / -1; grid-row: 2; }
      .w { grid-column: 2 / -1; grid-row: 3; }
    }
    .foot { margin: 0; padding: 8px 14px; border-top: 1px solid var(--moxi-border); font-size: 13px;
            color: var(--moxi-text-dim); overflow-wrap: anywhere; }
    .idle { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 12px; margin: 0; font-size: 13px; }
    .idle .tool { display: inline-flex; align-items: center; gap: 6px; color: var(--moxi-text); overflow-wrap: anywhere; }
    .jobs { margin-top: 14px; font-size: 13px; }
    .jobs > button { padding: 0; border: 0; background: none; color: var(--moxi-text-dim); font: inherit; text-align: left;
                     cursor: pointer; overflow-wrap: anywhere; }
    .jobs > button:hover { text-decoration: underline; }
    .jobs ul { margin: 6px 0 0; padding: 0; list-style: none; }
    .jobs li { display: flex; flex-wrap: wrap; align-items: center; gap: 2px 8px; padding: 4px 0;
               overflow-wrap: anywhere; }
    .jobs .all { display: inline-block; margin-top: 4px; color: var(--moxi-accent); }
    [hidden] { display: none; }
  `;

  static properties = {
    facts: { attribute: false },
    fresh: { state: true },
    jobsOpen: { state: true },
    renaming: { state: true },
    titleSaves: { state: true },
  };

  /** Other modules' facts about sessions and tools, as Home hands them. */
  facts: unknown = null;
  /** The launches made from Home in this browser that say `New`. */
  fresh: NewLaunches = {};
  /** The jobs line is open. */
  jobsOpen = false;
  /** The line whose title field is open, by its launch, and the field's text. */
  renaming: { request: string; value: string } | null = null;
  /** The titles being kept, by launch: `busy` while the page server keeps one, else the
   * refusal's words. */
  titleSaves: Record<string, { busy: boolean; problem: string | null }> = {};
  /** The three feeds while connected. */
  #feeds: Feeds | null = null;
  /** The same feeds kept across a disconnect: Home moving the host connects it again, and
   * what was read then is drawn and followed again with no read of its own. */
  #kept: Feeds | null = null;
  /** Counts the connections, so a read of an earlier one subscribes nothing. */
  #connects = 0;
  /** The last good reads of `/api/running` and `/api/queue`, and when `/api/running` was. */
  #running: Running | null = null;
  #queue: QueueJobs | null = null;
  #readAt: number | null = null;
  #stops: Array<() => void> = [];
  #timer: ReturnType<typeof setInterval> | undefined;
  #sized: ResizeObserver | null = null;
  /** The last report sent, as JSON; null until one is sent after a connect. */
  #told: string | null = null;
  #shown = (): void => {
    if (document.visibilityState !== "visible" || this.#feeds === null) return;
    void this.#feeds.running.refresh();
    void this.#feeds.queue.refresh();
    void this.#feeds.launches.refresh();
  };
  #tick = (): void => {
    if (document.visibilityState === "visible") this.requestUpdate();
  };
  #launched = (event: Event): void => {
    const request = (event as CustomEvent).detail?.request_id;
    if (typeof request !== "string" || request === "") return;
    this.#keep({ ...this.#stored(), [request]: Date.now() });
  };
  #storage = (event: StorageEvent): void => {
    if (event.key === null || event.key === NEW_KEY) this.fresh = this.#stored();
  };

  connectedCallback(): void {
    super.connectedCallback();
    this.#told = null;
    if (gateway()) {
      this.#tell(null);
      return;
    }
    const fresh = this.#kept === null;
    const feeds: Feeds = this.#kept ?? {
      running: new Feed<Running>(() => api("launcher", "api/running"), parseRunning, () => this.#changed()),
      queue: new Feed<QueueJobs>(() => api("launcher", "api/queue"), parseQueue, () => this.#changed()),
      launches: new Feed<Launches>(() => api("launcher", "api/launches"), parseLaunches, () => this.#changed()),
    };
    this.#kept = feeds;
    this.#feeds = feeds;
    const mine = (this.#connects += 1);
    // A feed is read on the first connection, and on a later one only when its last read
    // failed; the topic, which the shell answers with its last value, is followed after.
    const follow = <V>(feed: Feed<V>, topic: string): void => {
      const listen = (): void => {
        if (this.#connects === mine && this.isConnected) {
          this.#stops.push(subscribe("launcher", topic, (data) => feed.topic(data)));
        }
      };
      if (fresh || feed.failure !== null) void feed.refresh().then(listen);
      else listen();
    };
    follow(feeds.running, "running");
    follow(feeds.queue, "queue");
    follow(feeds.launches, "launches");
    this.fresh = this.#stored();
    document.addEventListener("visibilitychange", this.#shown);
    addEventListener(LAUNCHED_EVENT, this.#launched);
    addEventListener("storage", this.#storage);
    this.#timer = setInterval(this.#tick, TICK_MS);
    this.#sized = new ResizeObserver(() => this.#markWrapped());
    this.#sized.observe(this);
    this.#changed();
  }

  disconnectedCallback(): void {
    super.disconnectedCallback();
    this.#feeds = null;
    for (const stop of this.#stops) stop();
    this.#stops = [];
    clearInterval(this.#timer);
    this.#timer = undefined;
    this.#sized?.disconnect();
    this.#sized = null;
    document.removeEventListener("visibilitychange", this.#shown);
    removeEventListener(LAUNCHED_EVENT, this.#launched);
    removeEventListener("storage", this.#storage);
  }

  protected updated(changed: PropertyValues<this>): void {
    super.updated(changed);
    this.#markWrapped();
  }

  /** After a read or a topic event: the last good values kept, the report told. */
  #changed(): void {
    const feeds = this.#feeds;
    if (feeds === null) return;
    const running = feeds.running.value;
    if (feeds.running.failure === null && running?.state === "up") {
      if (running !== this.#running) this.#readAt = Date.now();
      this.#running = running;
    }
    const queue = feeds.queue.value;
    if (feeds.queue.failure === null && queue?.state === "up") this.#queue = queue;
    this.requestUpdate();
    if (feeds.running.gone) {
      this.#tell(null);
      return;
    }
    if (feeds.running.loading || feeds.queue.loading) return;
    this.#tell(toolsReport(this.#running, this.#queue, this.#unreadRunning() || this.#unreadQueue()));
  }

  #unreadRunning(): boolean {
    const feed = this.#feeds?.running;
    return feed !== undefined && !feed.loading && (feed.failure !== null || feed.value?.state === "error");
  }

  #unreadQueue(): boolean {
    const feed = this.#feeds?.queue;
    return feed !== undefined && !feed.loading && (feed.failure !== null || feed.value?.state === "error");
  }

  /** Tells Home the report, when it changed, and once after each connect. */
  #tell(report: unknown): void {
    const said = JSON.stringify(report);
    if (said === this.#told) return;
    this.#told = said;
    this.dispatchEvent(new CustomEvent("moxi-home-row", { detail: report, bubbles: true, composed: true }));
  }

  /** The launches that say `New`, as `localStorage` holds them; none when it can't be read. */
  #stored(): NewLaunches {
    try {
      return readNew(localStorage.getItem(NEW_KEY), Date.now());
    } catch {
      return {};
    }
  }

  /** Keeps `fresh` as the launches that say `New`, in `localStorage` too where it can. */
  #keep(fresh: NewLaunches): void {
    try {
      localStorage.setItem(NEW_KEY, JSON.stringify(fresh));
    } catch {
      // A storage that is full or refused keeps New in this tab only.
    }
    this.fresh = fresh;
  }

  /** Marks each head whose meters went under the name, so they align left there. */
  #markWrapped(): void {
    for (const head of this.renderRoot.querySelectorAll<HTMLElement>(".head")) {
      const meters = head.querySelector<HTMLElement>(".meters");
      const mark = head.firstElementChild as HTMLElement | null;
      const wrapped = meters !== null && mark !== null && meters.offsetTop > mark.offsetTop + mark.offsetHeight;
      head.toggleAttribute("data-wrapped", wrapped);
    }
  }

  #go(event: MouseEvent, href: string, request: string | null = null): void {
    if (request !== null && request in this.fresh) {
      const fresh = { ...this.fresh };
      delete fresh[request];
      this.#keep(fresh);
    }
    const where = placeOf(href);
    if (!plain(event) || where === null) return;
    event.preventDefault();
    go(where, { navigate, setAddress });
  }

  render() {
    const feeds = this.#feeds;
    if (gateway() || feeds === null || feeds.running.gone) return nothing;
    if (feeds.running.loading && this.#running === null) {
      return html`<section aria-label="Sessions"><p class="said" data-line="reading">Reading what runs…</p></section>`;
    }
    const runningFailed = this.#unreadRunning();
    if (this.#running === null) {
      return html`<section aria-label="Sessions">${runningFailed ? this.#failed(feeds.running.value) : nothing}</section>`;
    }
    const queueFailed = this.#unreadQueue();
    const launches = feeds.launches.failure === null && feeds.launches.value?.state === "up" ? feeds.launches.value : null;
    const desk = deskOf(this.#running, queueFailed ? null : this.#queue, launches, {
      facts: readFacts(this.facts), fresh: this.fresh, now: Date.now(), times, sessions: installed("sessions"),
    });
    const [first, ...rest] = desk.boxes;
    const idle = desk.idle.length === 0 ? nothing : html`<p class="idle" data-line="idle"><span class="dim">Nothing running on</span>${
      desk.idle.map((one) => html`<span class="tool" data-tool=${one.harness}><moxi-ui-harness size="small" name=${one.harness}
        label=${one.name}></moxi-ui-harness>${one.name}</span>`)}</p>`;
    const nothingFound = first === undefined && this.#running.installed_harnesses.length === 0;
    return html`<section aria-label="Sessions">
      ${runningFailed ? this.#failed(feeds.running.value) : nothing}
      ${first === undefined ? (nothingFound ? html`<moxi-ui-empty icon="session" line="No tool found"
          detail="Install Claude Code, Codex or another tool Moxi can start, and it shows here."></moxi-ui-empty>` : idle)
        : html`<div class=${rest.length > 0 ? "grid two" : "grid"}>
          <div class="col">${this.#box(first)}</div>
          ${rest.length === 0 && desk.idle.length === 0 ? nothing
            : html`<div class="col">${repeat(rest, (box) => box.harness, (box) => this.#box(box))}${idle}</div>`}
        </div>`}
      ${queueFailed ? html`<p class="said jobs" data-line="queue-failed">Can't read the queue.</p>` : this.#jobs(desk.others)}
    </section>`;
  }

  #failed(value: Running | null) {
    const detail = value?.state === "error" && value.detail ? ` ${value.detail}` : "";
    const at = this.#readAt === null ? "" : ` Last read ${times.clock(this.#readAt / 1000)}.`;
    return html`<p class="said" data-line="failed" role="status"><moxi-ui-mark quiet plain state="failed"
      aria-hidden="true"></moxi-ui-mark>Can't read what runs now.${detail}${at}</p>`;
  }

  #box(box: Box) {
    const id = `tool-${box.harness}`;
    return html`<section class="box" data-tool=${box.harness} aria-labelledby=${id}>
      <div class="head">
        <moxi-ui-harness size="large" name=${box.harness} label=${box.name}></moxi-ui-harness>
        <div class="title"><h2 id=${id}>${box.name}</h2><p class="sub" data-line="sub">${box.sub}</p></div>
        ${box.meters.length === 0 && box.notes.length === 0 ? nothing : html`<div class="meters">
          ${box.meters.map((meter) => html`<div class="meter" data-meter=${meter.label}><span class="dim">${meter.label}</span
            ><moxi-ui-meter value=${meter.value} max=${meter.max} tick=${meter.tick ?? nothing}
              label=${`${box.name} ${meter.label}`}></moxi-ui-meter><b>${meter.figure}</b></div>`)}
          ${box.notes.map((note) => html`<div class="note" data-note=${note.key}><moxi-ui-mark quiet plain state="yours"
            aria-hidden="true"></moxi-ui-mark><span class="dim">${note.label}</span><b>${note.words}</b></div>`)}
        </div>`}
      </div>
      ${box.lines.length === 0 ? nothing : html`<ul class="lines">${repeat(box.lines, (line) => line.key,
        (line) => this.#line(line))}</ul>`}
      ${box.foot === null ? nothing : html`<p class="foot" data-line="foot"><a href=${QUEUE_HREF}
        @click=${(event: MouseEvent) => this.#go(event, QUEUE_HREF)}>${box.foot.words}</a></p>`}
    </section>`;
  }

  #line(line: Line) {
    const context = line.context;
    const edit = this.renaming !== null && this.renaming.request === line.key && line.rename !== null
      ? this.renaming : null;
    return html`<li data-request=${line.key} data-state=${line.starting ? "starting" : "running"}>
      <span class="t" title=${line.time.title || nothing}>${line.time.text}</span>
      ${edit === null ? this.#name(line) : this.#field(line, edit.value)}
      ${edit !== null ? nothing : html`<span class=${context?.past ? "c past" : "c"}
        title=${context?.past ? "context past its limit" : nothing}>${
        context === null ? nothing : html`${context.past ? html`<moxi-ui-icon name="problem"></moxi-ui-icon><span
          class="vh">context past its limit</span>` : nothing}${context.text}`}</span>
      ${this.#work(line.work)}`}
      <span class=${line.state.heavy ? "s heavy" : "s"} title=${line.state.title || nothing}><moxi-ui-mark quiet plain
        state=${line.state.mark} aria-hidden="true"></moxi-ui-mark>${line.state.words}</span>
    </li>`;
  }

  /** The line's name, its `New` and `Rename`, and the save's words under it. */
  #name(line: Line) {
    const save = this.titleSaves[line.key];
    return html`<span class="n">${line.href === null ? html`<span title=${line.title || nothing}>${line.name}</span>`
        : html`<a href=${line.href} title=${line.title}
            @click=${(event: MouseEvent) => this.#go(event, line.href as string, line.key)}>${line.name}</a>`}${
        line.isNew && !line.starting ? html`<span class="new">New</span>` : nothing}${
        line.rename === null ? nothing : html`<button type="button" class="rename" aria-label=${`Rename ${line.name}`}
          ?disabled=${save?.busy === true} @click=${() => void this.#openTitle(line)}>Rename</button>`}${
        save === undefined ? nothing : save.busy ? html`<span class="saved dim" data-line="title-save">Saving</span>`
          : html`<span class="saved problem" role="alert" data-line="title-save">${save.problem}</span>`}</span>`;
  }

  /** The title field in the name's place, with its count of `TITLE_MAX_CHARS`. */
  #field(line: Line, value: string) {
    return html`<span class="n editing"><input class="title-field" type="text" maxlength=${TITLE_MAX_CHARS}
        aria-label=${`Title for ${line.name}`} aria-describedby="title-help" .value=${value}
        @input=${(event: Event) => {
          this.renaming = { request: line.key, value: (event.target as HTMLInputElement).value };
        }}
        @keydown=${(event: KeyboardEvent) => this.#titleKey(event, line)}
      ><span class="count dim" id="title-help">${value.trim().length}/${TITLE_MAX_CHARS} · Enter keeps · Esc
        leaves</span></span>`;
  }

  async #openTitle(line: Line): Promise<void> {
    this.renaming = { request: line.key, value: line.rename ?? "" };
    await this.updateComplete;
    const field = this.renderRoot.querySelector<HTMLInputElement>(
      `li[data-request="${CSS.escape(line.key)}"] input.title-field`);
    field?.focus();
    field?.select();
  }

  #titleKey(event: KeyboardEvent, line: Line): void {
    if (event.key === "Escape") {
      event.preventDefault();
      this.renaming = null;
      void this.#focusRename(line.key);
    } else if (event.key === "Enter" && !event.isComposing) {
      event.preventDefault();
      const value = (event.target as HTMLInputElement).value;
      this.renaming = null;
      void this.#focusRename(line.key);
      if (value.trim() !== (line.rename ?? "")) void this.#keepTitle(line.key, value);
    }
  }

  async #focusRename(request: string): Promise<void> {
    await this.updateComplete;
    this.renderRoot.querySelector<HTMLButtonElement>(`li[data-request="${CSS.escape(request)}"] button.rename`)
      ?.focus();
  }

  /** Asks the page server to keep `value` as the launch's title. The line keeps its name
   * until the running sessions are read again with the title kept. */
  async #keepTitle(request: string, value: string): Promise<void> {
    this.titleSaves = { ...this.titleSaves, [request]: { busy: true, problem: null } };
    let problem: string | null;
    try {
      const answer = await api("launcher", "api/title", { request, title: value });
      const refused = answer.data?.refused;
      if (answer.status === 200 && answer.data !== null && !refused) {
        problem = null;
        await Promise.all([this.#feeds?.running.refresh(), this.#feeds?.launches.refresh()]);
      } else {
        problem = typeof refused?.problem === "string" && refused.problem
          ? refused.problem : `The title wasn't kept (${answer.status}).`;
      }
    } catch {
      problem = "The title wasn't kept: the page server didn't answer.";
    }
    const saves = { ...this.titleSaves };
    if (problem === null) delete saves[request];
    else saves[request] = { busy: false, problem };
    this.titleSaves = saves;
  }

  #work(work: LineWork) {
    switch (work.kind) {
      case "link":
        return html`<span class="w">${work.href === null ? html`<span class="work">${work.text}</span>`
          : html`<a class="work" href=${work.href} @click=${(event: MouseEvent) => this.#go(event, work.href as string)}>${
            work.text}</a>`}</span>`;
      case "step":
        return html`<span class="w">${work.text}</span>`;
      case "said":
        return html`<span class="w dim" title=${work.title}><span class="x60">${work.wide}</span><span
          class="x40">${work.narrow}</span></span>`;
      default:
        return nothing;
    }
  }

  #jobs(jobs: readonly QueueJob[]) {
    const line = jobsLine(jobs);
    if (line === null) return nothing;
    return html`<div class="jobs" data-line="jobs">
      <button type="button" aria-expanded=${this.jobsOpen ? "true" : "false"} aria-controls="jobs-list"
        @click=${() => { this.jobsOpen = !this.jobsOpen; }}>${line.text}</button>
      ${this.jobsOpen ? html`<ul id="jobs-list">${jobLines(jobs).map((job) => html`<li data-job=${job.key}>
          <moxi-ui-harness size="small" name=${job.harness} label=${job.kind}></moxi-ui-harness><span>${job.name}</span><span
            class="dim">${job.kind}</span>${job.reason === null ? nothing : html`<span class="dim">${job.reason}</span>`}</li>`)}
        </ul><a class="all" href=${QUEUE_HREF} @click=${(event: MouseEvent) => this.#go(event, QUEUE_HREF)}>The whole queue</a>`
        : nothing}
    </div>`;
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, LauncherTools);
