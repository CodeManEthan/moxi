// <moxi-turns-page route="...">: turns' panel, the live list of the sessions turns can
// reach, in the kit's frame (`kitStyles`): the page's column, `.moxi-page`, and from top
// to bottom:
//
// - The header: the title, `Live sessions`; under it the summary line, each drawn group's
//   count (`1 problem · 2 waiting · 3 idle · 1 working`), each number in the text colour;
//   `Settings › turns` at its right as a quiet link.
// - `Reading…` while the first read is out, past its first 400 ms.
// - A failure notice while the route fails (`Moxi can't read the live sessions`, what it
//   answered, and when it was last read) or the page server's last scan failed (`Moxi
//   couldn't look for sessions` and why).
// - One box holding one table, `Live sessions`: its column labels (Session, Where, State,
//   News, Harness), then each group as a heading row with its name and count, its rows
//   under it in order. A session is a `<moxi-ui-row layout="table">` whose cells and
//   problem line come from `rows-model.ts`; its chevron opens and closes it. A box under
//   960 px drops Harness, then Where; the opened row says both. At 720 px and under each
//   row is a stacked card. While the route fails the last rows read stay, dim, with no
//   chevron, and none opens.
// - With no session, `<moxi-ui-empty>` in the table's place.
// - The reach line, dim, then a dim line for each of its notes (an address whose session
//   isn't running).
//
// It places what `frame-model.ts`, `rows-model.ts` and `opened-model.ts` return and
// decides nothing about what is shown; every word comes from there and goes into the page
// as text. One row is open at a time, and the page writes what is open into its address
// (`session/<key>`), in place of the entry it is on, so Back leaves the page. It only
// reads: nothing on it acts on a session.
//
// It reads `/api/sessions`, then follows the topic `sessions`, which carries the whole list
// at each change, and reads the route again when its tab is shown again. With launcher
// installed, and not on the phone, it reads launcher's `/api/running` the same way, then
// its topic `running`, and a launch paired one to one with a row by session id names it
// (`launch-model.ts`); a read that fails names none, and nothing is said of it. Not on the
// phone, it reads `/api/interactions` the same way, then its topic `interactions`, and
// `/api/asks` while some session's `asks` lists an id: when a list names an id it holds no
// record of, when its tab is shown again, and on each visible redraw (`AskRecords` in
// `ask-words.ts`). A waiting row's State cell gives its oldest open request's time and
// its News cell leads with the request (`asks: git push`) once every listed request is
// read. Until then, or after a read that fails, the row shows `waiting` alone. The page
// redraws once a minute for the day words across midnight.

import { css, html, LitElement, noChange, nothing } from "lit";
import type { TemplateResult } from "lit";
import { Directive, directive, PartType } from "lit/directive.js";
import type { ElementPart, PartInfo } from "lit/directive.js";
import { repeat } from "lit/directives/repeat.js";
import {
  api, gateway, installed, kitStyles, navigate, setAddress, subscribe, times, WaitClock,
} from "/m/ui/client.js";

import { AskRecords, Records, waitsBySession } from "./ask-words.ts";
import type { Interaction } from "./ask-words.ts";
import { Feed, parseList } from "./feed.ts";
import type { Session, SessionList } from "./feed.ts";
import {
  addressRoute, COPIED, COPIED_MS, COPY, frameOf, parseAddress, READING_AFTER_MS, readingLine, REDRAW_MS,
  SETTINGS_LINK, SETTINGS_ROUTE,
} from "./frame-model.ts";
import type { Address, Alert, Frame, ReachLine } from "./frame-model.ts";
import { launchesOf, parseRunning } from "./launch-model.ts";
import type { Running } from "./launch-model.ts";
import { COPY_ID, LABELS, openedOf } from "./opened-model.ts";
import type { AgentsLines } from "./opened-model.ts";
import { COLUMNS, DOT, GROUP_ICONS, GROUP_NAMES, rowCells, summaryOf } from "./rows-model.ts";
import type { Group, GroupView, Launch } from "./rows-model.ts";

const TAG = "moxi-turns-page";
/** The page's title, and the name of its table. */
const TITLE = "Live sessions";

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
const attributes = directive(Attributes);

/** A row's attributes: its name for the chevron's, its problem line, and whether it opens;
 * `acts` is false for the last rows kept while the route fails, which neither open nor
 * toggle. */
function rowAttributes(name: string, note: string | null, open: boolean, acts: boolean): Record<string, string | null> {
  const flag = (on: boolean): string | null => (on ? "" : null);
  return { name, note, toggles: flag(acts), open: flag(open && acts) };
}

// What the kit leaves to the page: the table's columns and the ones a narrow box drops,
// the opened row's labelled lines, the reach line and its notes. Colour from the theme's
// tokens alone; the accent is the focus ring alone.
const STYLES = css`
  :host { display: block; min-width: 0; line-height: 20px; }
  * { box-sizing: border-box; outline-color: var(--moxi-accent); }
  p { margin: 0; }
  a { color: inherit; }
  code { font: 12px/18px var(--moxi-font-mono); color: var(--moxi-text); overflow-wrap: anywhere; }

  .reading { margin-bottom: var(--moxi-space-5); color: var(--moxi-text-dim); }
  moxi-ui-notice { display: block; margin-bottom: var(--moxi-space-5); }
  .moxi-section { margin-bottom: 0; }

  .sessions { --moxi-row-columns: minmax(0, 2.5fr) minmax(0, 1.4fr) minmax(0, 1.6fr) minmax(0, 2.0fr) 128px; }
  .time { white-space: nowrap; }
  /* A narrow box drops Harness, then Where; above 720 px only, as the card shows every cell. */
  @media (min-width: 721px) {
    @container (max-width: 959px) {
      .sessions { --moxi-row-columns: minmax(0, 2.4fr) minmax(0, 1.4fr) minmax(0, 1.6fr) minmax(0, 2.1fr); }
      .sessions .c-harness { display: none; }
    }
    @container (max-width: 799px) {
      .sessions { --moxi-row-columns: minmax(0, 2.4fr) minmax(0, 1.6fr) minmax(0, 2.1fr); }
      .sessions .c-where { display: none; }
    }
  }
  .grp + .grp > .moxi-group { border-top: 1px solid var(--moxi-border); }
  .moxi-group .moxi-chip { margin-left: var(--moxi-space-1); }
  /* The last rows read while the route fails: every word dim. */
  .stale moxi-ui-row { --moxi-text: var(--moxi-text-dim); }

  .foot { margin-top: var(--moxi-space-3); font-size: 13px; line-height: 18px; color: var(--moxi-text-dim);
          overflow-wrap: anywhere; }
  .note { padding-top: var(--moxi-space-1); font-size: 13px; line-height: 18px; color: var(--moxi-text-dim);
          overflow-wrap: anywhere; }

  /* The opened row: one line each, its dim label at the left. A busy agent's state is in
     the text colour, the rest of the agents' states dim. */
  .det { padding-top: var(--moxi-space-2); border-top: 1px solid var(--moxi-border); font-size: 13px; line-height: 18px;
         color: var(--moxi-text); cursor: auto; }
  .det .r { display: grid; grid-template-columns: 92px minmax(0, 1fr); padding: 3px 0; align-items: baseline; }
  .det .k, .det .d { color: var(--moxi-text-dim); }
  .det .f { min-width: 0; overflow-wrap: anywhere; }
  .det .acts { padding: var(--moxi-space-2) 0 0 92px; }

  @media (max-width: 720px) {
    /* The label row is not drawn: the first heading row takes the box's top corners. */
    .moxi-labels + .grp > .moxi-group { border-radius: var(--moxi-radius-lg) var(--moxi-radius-lg) 0 0; }
    .det .r { grid-template-columns: minmax(0, 1fr); }
    .det .acts { padding-left: 0; }
  }
`;

/** A 12-hour time in worded text: `8:15 PM`. */
const HALF_DAY_TIME = /(\d{1,2}:\d{2} [AP]M)/;

/** `words` with each 12-hour time in one piece, so that a line never breaks before its AM
 * or PM. */
function wholeTimes(words: string): unknown[] {
  return words.split(HALF_DAY_TIME).map((part, i) => i % 2 === 1 ? html`<span class="time">${part}</span>` : part);
}

export class TurnsPage extends LitElement {
  static styles = [kitStyles, STYLES];

  static properties = {
    route: { type: String },
  };

  route = "";
  #feed: Feed<SessionList> | null = null;
  #stop: (() => void) | null = null;
  /** Launcher's running launches as last read; null when not read, not readable, or not
   * installed. */
  #running: Running | null = null;
  #stopRunning: (() => void) | null = null;
  #runningOut = false;
  #runningAgain = false;
  /** The open requests, read off the phone only. */
  #records: Records | null = null;
  #asks: AskRecords | null = null;
  #stopRecords: (() => void) | null = null;
  /** The address: the route as given, then each row opened or closed here. */
  #address: Address = { key: null, unknown: false };
  /** The first read's wait, for its `Reading…`. */
  #waited = new WaitClock(READING_AFTER_MS);
  /** Which copy act reads `Copied`. */
  #copied: string | null = null;
  #copyTimer: ReturnType<typeof setTimeout> | undefined;
  #redrawTimer: ReturnType<typeof setInterval> | undefined;
  #shown = (): void => {
    if (document.visibilityState !== "visible") return;
    void this.#feed?.refresh();
    void this.#readRunning();
    void this.#records?.refresh();
    void this.#asks?.refresh();
  };

  connectedCallback(): void {
    super.connectedCallback();
    this.#waited.start(() => this.requestUpdate());
    const feed = new Feed<SessionList>(() => api("turns", "api/sessions"), parseList, () => {
      if (feed.value !== null) this.#asks?.sessions(feed.value.sessions, feed.now());
      this.requestUpdate();
    });
    this.#feed = feed;
    void feed.refresh().then(() => {
      if (this.#feed === feed) this.#stop = subscribe("turns", "sessions", (data) => feed.topic(data));
    });
    if (this.#readsLauncher()) {
      void this.#readRunning().then(() => {
        if (this.#feed === feed) {
          this.#stopRunning = subscribe("launcher", "running", (data) => {
            this.#running = parseRunning(data);
            this.requestUpdate();
          });
        }
      });
    }
    if (!gateway()) {
      const records = new Records(() => api("turns", "api/interactions"), () => this.requestUpdate());
      this.#records = records;
      this.#asks = new AskRecords(() => api("turns", "api/asks"), () => this.requestUpdate());
      void records.refresh().then(() => {
        if (this.#records === records) {
          this.#stopRecords = subscribe("turns", "interactions", (data) => records.topic(data));
        }
      });
    }
    document.addEventListener("visibilitychange", this.#shown);
    this.#redrawTimer = setInterval(() => {
      if (document.visibilityState === "visible") void this.#asks?.refresh();
      this.requestUpdate();
    }, REDRAW_MS);
  }

  disconnectedCallback(): void {
    super.disconnectedCallback();
    this.#feed?.close();
    this.#feed = null;
    this.#stop?.();
    this.#stop = null;
    this.#stopRunning?.();
    this.#stopRunning = null;
    this.#running = null;
    this.#records?.close();
    this.#records = null;
    this.#asks?.close();
    this.#asks = null;
    this.#stopRecords?.();
    this.#stopRecords = null;
    document.removeEventListener("visibilitychange", this.#shown);
    this.#waited.stop();
    clearTimeout(this.#copyTimer);
    clearInterval(this.#redrawTimer);
  }

  protected willUpdate(changed: Map<PropertyKey, unknown>): void {
    if (changed.has("route")) this.#address = parseAddress(this.route);
  }

  // -- launcher ----------------------------------------------------------------------------

  /** Whether the panel reads launcher: installed, and not on the phone. */
  #readsLauncher(): boolean {
    return installed("launcher") && !gateway();
  }

  /** Reads launcher's running launches; one read at a time, and one more after it when
   * asked meanwhile. A read that fails names no row. */
  async #readRunning(): Promise<void> {
    if (!this.#readsLauncher()) return;
    if (this.#runningOut) {
      this.#runningAgain = true;
      return;
    }
    this.#runningOut = true;
    try {
      do {
        this.#runningAgain = false;
        let answer;
        try {
          answer = await api("launcher", "api/running");
        } catch {
          answer = { status: 0, data: null };
        }
        if (!this.isConnected) return;
        this.#running = answer.status === 200 ? parseRunning(answer.data) : null;
        this.requestUpdate();
      } while (this.#runningAgain);
    } finally {
      this.#runningOut = false;
    }
  }

  // -- the address -------------------------------------------------------------------------

  /** Opens `key`'s row, or closes the open one with null, and writes the address in place
   * of the entry the page is on. */
  #open(key: string | null): void {
    this.#address = { key, unknown: false };
    try {
      setAddress("turns", addressRoute(key));
    } catch {
      // turns' panel is not the one shown (the page is placed elsewhere): no address to write.
    }
    this.requestUpdate();
  }

  // -- acts --------------------------------------------------------------------------------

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

  #copyButton(what: string, text: string, label: string = COPY) {
    return html`<button type="button" class="moxi-button moxi-small" data-action=${`copy-${what}`}
      @click=${() => void this.#copy(what, text)}>${this.#copied === what ? COPIED : label}</button>`;
  }

  #link(module: string, route: string, text: string, action: string) {
    return html`<a class="moxi-button moxi-quiet" href=${`/m/${module}/${route}`} data-action=${action}
      @click=${(event: MouseEvent) => {
        if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        navigate(module, route);
      }}>${text}</a>`;
  }

  // -- drawing -----------------------------------------------------------------------------

  /** The panel now. */
  protected frame(): Frame | null {
    const feed = this.#feed;
    if (feed === null) return null;
    return frameOf(feed, this.#address, installed("launcher"), Date.now() / 1000, times);
  }

  render() {
    const frame = this.frame();
    if (frame === null || frame.state === "gone") return nothing;
    const reading = readingLine(frame, this.#waited.waitedMs());
    const now = Date.now() / 1000;
    const list = this.#feed?.value;
    const home = list?.home ?? null;
    const sessions = list?.sessions ?? [];
    const launches = launchesOf(this.#readsLauncher() ? this.#running : null, sessions);
    const waits = waitsBySession(sessions, { interactions: this.#records?.records ?? null,
                                             asks: this.#asks?.records ?? null });
    const asks = new Map([...waits].map(([key, held]) => [key, held.records]));
    return html`<div class="moxi-page" data-state=${frame.state}>
      ${this.#header(frame)}
      ${reading !== null ? html`<p class="reading" data-line="reading" role="status">${reading}</p>` : nothing}
      ${frame.alert !== null ? this.#alert(frame.alert) : nothing}
      ${frame.groups.length > 0 ? this.#table(frame, now, home, launches, asks) : nothing}
      ${frame.empty !== null ? html`<moxi-ui-empty icon="session" line=${frame.empty} data-line="empty"></moxi-ui-empty>` : nothing}
      ${frame.reach !== null ? html`<p class="foot" data-part="foot"><span data-line="reach">${
        this.#reach(frame.reach)}</span></p>` : nothing}
      ${frame.notes.map((line) => html`<p class="note" data-line="note" role="status">${line}</p>`)}
    </div>`;
  }

  /** The title, the summary line of the groups' counts, and `Settings › turns`, which the
   * loading state leaves out. */
  #header(frame: Frame) {
    const counts = summaryOf(frame.groups);
    return html`<div class="moxi-header" data-part="header">
      <div>
        <h1 class="moxi-title">${TITLE}</h1>
        ${counts.length > 0 ? html`<p class="moxi-summary" data-line="summary">${counts.map((count, i) =>
          html`${i > 0 ? DOT : nothing}<b>${count.count}</b> ${count.words}`)}</p>` : nothing}
      </div>
      ${frame.state === "loading" ? nothing : html`<div class="moxi-header-acts">${
        this.#link("ui", SETTINGS_ROUTE, SETTINGS_LINK, "settings")}</div>`}
    </div>`;
  }

  #alert(alert: Alert) {
    const cause = alert.lastRead === null ? alert.rest : `${alert.rest} ${alert.lastRead}`;
    return html`<moxi-ui-notice kind="failure" data-part="alert" role="status" summary=${alert.lead}
      cause=${cause}></moxi-ui-notice>`;
  }

  /** The one table: its column labels, then each group's heading row and rows. */
  #table(frame: Frame, now: number, home: string | null, launches: Map<string, Launch>,
         asks: Map<string, Interaction[]>) {
    const failed = frame.state === "failed";
    return html`<section class="moxi-section" data-part="sessions">
      <div class="moxi-box">
        <div class=${failed ? "moxi-table sessions stale" : "moxi-table sessions"} role="table" aria-label=${TITLE}>
          <div class="moxi-labels" role="row">${COLUMNS.map((column) =>
            html`<div role="columnheader" class=${`c-${column.key}`}>${column.label}</div>`)}<div
            role="columnheader"><span class="moxi-visually-hidden">Open</span></div></div>
          ${repeat(frame.groups, (group) => group.group, (group) => this.#group(group, frame.open, !failed, now,
                                                                                home, launches, asks))}
        </div>
      </div>
    </section>`;
  }

  #group(group: GroupView, openKey: string | null, acts: boolean, now: number, home: string | null,
         launches: Map<string, Launch>, asks: Map<string, Interaction[]>) {
    return html`<div class="grp" role="rowgroup" data-group=${group.group}>
      <div class="moxi-group" role="row"><div role="cell"><moxi-ui-icon name=${GROUP_ICONS[group.group]}></moxi-ui-icon><span
        data-line="group">${GROUP_NAMES[group.group]}</span><span class="moxi-chip moxi-count"
        data-line="count">${group.sessions.length}</span></div></div>
      ${repeat(group.sessions, (session) => session.key,
               (session) => this.#row(session, group.group, openKey, acts, now, home,
                                      launches.get(session.key) ?? null,
                                      asks.get(session.key) ?? []))}
    </div>`;
  }

  /** The reach line's words, with the install command as code and `Copy` where it names one. */
  #reach(line: ReachLine): TemplateResult {
    return html`${line.text}${line.command !== null ? html`<code>${line.command}</code> ${
      this.#copyButton("command", line.command)}` : nothing}${line.after ?? nothing}`;
  }

  #row(session: Session, group: Group, openKey: string | null, acts: boolean, now: number, home: string | null,
       launch: Launch | null, asks: readonly Interaction[]) {
    const open = acts && session.key === openKey;
    const cells = rowCells(session, group, now, times, launch, asks);
    const toggle = (): void => this.#open(open ? null : session.key);
    return html`<moxi-ui-row layout="table" data-key=${session.key}
        ${attributes(rowAttributes(cells.name, cells.note, open, acts))} @moxi-row-toggle=${toggle}>
      <div slot="cell" role="cell" class="c-session" data-col="session">${wholeTimes(cells.name)}</div>
      <div slot="cell" role="cell" class="c-where" data-col="where" data-label="Where">${cells.where ?? nothing}</div>
      <div slot="cell" role="cell" class="c-state" data-col="state"><span class="moxi-state"><moxi-ui-mark plain
        state=${cells.state.mark}></moxi-ui-mark><span class=${cells.state.need ? "moxi-need" : ""}>${
        wholeTimes(cells.state.words)}</span></span></div>
      <div slot="cell" role="cell" class="c-news" data-col="news">${cells.news ?? nothing}</div>
      <div slot="cell" role="cell" class="c-harness" data-col="harness" data-label="Harness">${cells.harness}</div>
      ${open ? this.#opened(session, home, now, launch) /* noqa: MX7 -- now passed on */ : nothing}
    </moxi-ui-row>`;
  }

  /** The opened row's lines, each under its label and only when its fact is there, then
   * `Copy id` while the session has an id. */
  #opened(session: Session, home: string | null, now: number, launch: Launch | null) {
    const opened = openedOf(session, home, now, times, launch);
    const line = (key: keyof typeof LABELS, body: unknown) => html`<div class="r" data-line=${key.replace(/[A-Z]/g, (c) => `-${c.toLowerCase()}`)}>
      <span class="k">${LABELS[key]}</span><div class="f">${body}</div></div>`;
    return html`<div class="det" data-part="opened">
      ${opened.now !== null ? line("now", opened.now) : nothing}
      ${opened.agents !== null ? line("agents", this.#agents(opened.agents)) : nothing}
      ${opened.promptBox !== null ? line("promptBox", opened.promptBox) : nothing}
      ${line("session", opened.session)}
      ${opened.where !== null ? line("where", opened.where) : nothing}
      ${opened.details !== "" ? line("details", opened.details) : nothing}
      ${opened.copyId !== null ? html`<div class="acts">${this.#copyButton("id", opened.copyId, COPY_ID)}</div>`
        : nothing}
    </div>`;
  }

  #agents(agents: AgentsLines) {
    return html`${agents.entries.map((entry) => html`<p data-agent=${entry.id}>${entry.text} · <span
        class=${entry.busy ? "" : "d"} data-busy=${entry.busy ? "true" : "false"}>${entry.state}</span></p>`)}${
      agents.notKnown !== null ? html`<p class="d" data-line="not-known">${agents.notKnown}</p>` : nothing}`;
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, TurnsPage);
