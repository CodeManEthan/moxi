// <moxi-sessions-thread route="<harness>/<session>">: one session's page, which sessions'
// page places at a session's address. Its head names the session and says what it runs
// on; under it the session's turns, `Earlier` to page back, and its subagents (`view.ts`).
//
// The head: the link back to the list, the session's name and where it runs, launcher's
// state of a running launch (its own `state` component, placed beside the name), and
// `Refresh` on one line; under it the facts, one line each, `Session` and `Cache`; then
// `Details`, which shows and hides the header's other facts, `Copy id`, and, for a session
// no launch runs now, its `Resume` command with `Copy`. What each says, and which module
// it comes from, is `thread.ts`'s. A module not installed is not read and its fact is
// left out with no gap; a read that fails drops only its own fact.
//
// A session the list does not hold (a subagent, a thread another one started) keeps the
// view's own heading and its facts in the open, as before.
//
// Reads: every one at the page's open, on `Refresh` and when its tab is shown again, and
// every 30 s while the tab is shown. launcher's running launches and cache's clocks follow
// their topics as well.
//
// With launcher installed, opening a Claude Code session asks launcher once whether a
// launch holds it (`/api/state`); where launcher refuses it as never launched and its head
// says a person started it, the line at the session's start says it was started by hand
// (`startedLine`).

import { css, html, nothing, unsafeCSS } from "lit";
import { repeat } from "lit/directives/repeat.js";
import { api, installed, navigate, place, subscribe } from "/m/ui/client.js";

import {
  bgWords, DEFAULT_LEVELS, deliveryWords, firstLine, hookWords, KIND_COLOURS, KIND_NAMES, KIND_WORDS, KINDS, kindOf,
  loadedFrom, MAIL_PAGES, MAIL_STATE_PATH, mailPath, namedPath, parseMailPage, parseNamed, parseOperators,
  roundWords, spanBounds, startHooksOf, startWords, threadOf, toolsWords, toWords,
} from "./activity.ts";
import type { Kind, Level, Mail, Named, ThreadItem } from "./activity.ts";

import { clockOf, clocksRead, clocksTopic, CLOCKS_PATH, CLOCKS_TOPIC, serverNow } from "./clocks.ts";
import type { Clocks } from "./clocks.ts";
import { Feed } from "./feed.ts";
import { parseSession } from "./list-feed.ts";
import type { SessionAnswer } from "./list-feed.ts";
import { folderWords, LOCAL, rowName, timeWords } from "./list.ts";
import { COPIED, COPY, COPY_ID, openedStatus, RESUME } from "./opened.ts";
import { notLaunched, RUNNING_PATH, RUNNING_TOPIC, statePath } from "./running.ts";
import { BASE, VIEW } from "./styles.ts";
import { cacheOf, headOf, launchesOf, launchOf, nameOfPath, parseSpans, parseUsage, usagePath } from "./thread.ts";
import type { Launch, Span, UsageFacts } from "./thread.ts";
import type { Row } from "./feed.ts";
import { detailFields, headPath, headView, startedLine } from "./transcript.ts";
import { SessionView } from "./view.ts";
import { fmtBytes, headerFields, headingOf, parseRoute, routeOf, textView, windowView } from "./views.ts";
import type { EntryView, Item, Pages, Target } from "./views.ts";

const TAG = "moxi-sessions-thread";

/** How often every read is made again while the tab is shown. */
export const EVERY_MS = 30_000;

const STYLES = [BASE, VIEW, css`
  :host { display: block; max-width: 780px; margin: 0 auto; padding: 4px 0 16px; font-size: 14px; line-height: 20px; }
  .crumb { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 12px; min-width: 0; padding: 0 2px;
           color: var(--moxi-text-dim); }
  .crumb .c { flex: 1 1 auto; min-width: 0; overflow-wrap: anywhere; }
  .crumb .sep { margin: 0 9px; }
  .crumb .nm { color: var(--moxi-text); font-weight: 600; }
  .crumb .wh { margin-left: 8px; font-size: 13px; }
  .crumb a, .crumb button, .tools button { flex: none; padding: 0; border: 0; border-radius: 0; background: none;
                                           color: inherit; font: inherit; text-decoration: none; cursor: pointer; }
  .crumb button:hover:not(:disabled), .tools button:hover:not(:disabled) { background: none; }
  .crumb a { color: var(--moxi-text); }
  .facts { display: grid; grid-template-columns: max-content minmax(0, 1fr); gap: 1px 12px; margin: 6px 0 0; padding: 0 2px;
           font-size: 13px; line-height: 18px; }
  .facts dt { color: var(--moxi-text-dim); font-size: inherit; }
  .facts dd { margin: 0; min-width: 0; overflow-wrap: anywhere; }
  .d { color: var(--moxi-text-dim); }
  .tools { display: flex; flex-wrap: wrap; align-items: baseline; gap: 2px 16px; margin-top: 4px; padding: 0 2px;
           font-size: 13px; line-height: 18px; color: var(--moxi-text-dim); }
  .tools .resume { display: flex; flex-wrap: wrap; gap: 2px 8px; align-items: baseline; min-width: 0; }
  .tools .resume code { color: var(--moxi-text); }
  .tools button { text-decoration: underline; text-underline-offset: 2px; }
  .st.dim { color: var(--moxi-text-dim); }
  section { margin-top: 16px; }
  section[data-part="window"], section[data-state="refused"], section[data-state="failed"] {
    border-left: 1px solid var(--moxi-border); }
  .problem, a, button.link { color: var(--moxi-text); }
  .warn { color: var(--moxi-text-dim); }
  .msg[data-role="user"] { border-left-color: var(--moxi-border-strong); }
  .line.result[data-error="true"], .word { color: var(--moxi-text); }
  .rule[data-marker="compaction"], .rule[data-marker="turn_aborted"], .rule[data-marker="rollback"],
  .rule[data-marker="synthetic"] { color: var(--moxi-text-dim); }
  .thread { gap: 8px; }
  .thread > li { border-radius: var(--moxi-radius); }
  .thread > li.fresh { animation: fresh 2.4s ease-out; }
  @keyframes fresh { from { background-color: var(--moxi-accent-soft); } to { background-color: transparent; } }
  @media (prefers-reduced-motion: reduce) { .thread > li.fresh { animation: none; } }
  .msg[data-role="you"] { border-left-color: var(--moxi-border-strong); }
  .msg .t, .mini .t, .card-head .t { color: var(--moxi-text-dim); font-weight: normal; white-space: nowrap; }
  .tools { padding-left: 11px; font-size: var(--moxi-font-size-sm); }
  .tools > .fold { color: var(--moxi-text-dim); }
  .tools > ol { margin-top: 4px; }
  .tools > ol[hidden] { display: none; }
  .mk { flex: none; display: inline-block; width: 9px; height: 9px; background: var(--kc); }
  .mk[data-m="mail"] { border-radius: 2px; }
  .mk[data-m="foryou"] { border-radius: 50%; }
  .mk[data-m="round"] { transform: rotate(45deg) scale(0.82); }
  .mk[data-m="hook"] { width: 5px; height: 11px; border-radius: 1px; }
  .mk[data-m="bg"] { background: none; border: 2px solid var(--kc); border-radius: 50%; }
  .mini { display: flex; gap: 8px; align-items: center; min-width: 0; padding: 0 4px 0 10px; font-size: 13px;
          line-height: 20px; color: var(--moxi-text-dim); }
  .mini .kl { color: var(--kc); font-weight: 600; white-space: nowrap; }
  .mini .tx { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--moxi-text); }
  .card { border: 1px solid var(--kc); border-radius: var(--moxi-radius); background: var(--moxi-bg); font-size: 13px; }
  .card-head { display: grid; grid-template-columns: 8.4em minmax(0, 1fr) auto; gap: 10px; align-items: baseline; width: 100%;
               padding: 5px 10px; border: 0; border-radius: var(--moxi-radius); background: none; color: var(--moxi-text);
               text-align: left; }
  .card-head .k { display: inline-flex; gap: 7px; align-items: center; color: var(--kc); font-weight: 600; white-space: nowrap; }
  .card-head .ar { width: 0.8em; color: var(--moxi-text-dim); font-weight: normal; }
  .card-head .sum { min-width: 0; overflow-wrap: anywhere; }
  .card-body { display: grid; gap: 6px; min-width: 0; padding: 4px 10px 10px calc(8.4em + 20px); }
  .card-body pre.box, .card-body .box { margin: 0; padding: 6px 8px; border-radius: var(--moxi-radius); background: var(--moxi-bg-sunken);
                                        white-space: pre-wrap; overflow-wrap: anywhere; font-family: var(--moxi-font-mono);
                                        font-size: var(--moxi-font-size-sm); max-height: 24em; overflow: auto; }
  .card-body .inj { gap: 4px; }
  .card-body summary { cursor: pointer; }
  ${unsafeCSS(KINDS.map((kind) => `[data-kind="${kind}"] { --kc: ${KIND_COLOURS[kind]}; }`).join("\n"))}
  @media (max-width: 720px) {
    .card-head { grid-template-columns: minmax(0, 1fr) auto; }
    .card-head .k { grid-column: 1 / -1; }
    .card-body { padding-left: 10px; }
  }
`];

/** What a read gave: its value, or null where its module is not installed, it has not
 * answered yet, or its last read failed (a failed read drops what it showed). */
type Kept<V> = V | null;

export class SessionThread extends SessionView {
  static styles = STYLES;

  static properties = {
    route: { type: String },
  };

  route = "";

  #loadedFor: string | null = null;
  /** sessions' answer for the one session the route names: its row and its facts. */
  #head: Feed<SessionAnswer> | null = null;
  #details = false;
  #byHand: { route: string; yes: boolean } | null = null;
  #spans: Kept<Span[]> = null;
  #running: Kept<Launch[]> = null;
  #clocks: Kept<Clocks> = null;
  #usage: Kept<UsageFacts> = null;
  /** The session id launcher's state component was placed for. */
  #stateFor: string | null = null;
  #copied: string | null = null;
  #stops: (() => void)[] = [];
  #timer: ReturnType<typeof setInterval> | undefined;
  /** comms' addresses for the operator, and its mail for each span of the session's name
   * in the records' span; rounds' read of each such span. */
  #operators: Kept<string[]> = null;
  #mail: Kept<{ span: Span; messages: Mail[] }[]> = null;
  #named: Kept<{ span: Span; named: Named }[]> = null;
  /** The oldest record's time the activity was last read back to, and that read's count. */
  #activityFrom: number | null = null;
  #activityReads = 0;
  /** Whether the records are drawn as the thread (a session the list holds). */
  #threading = false;
  /** The cards opened or closed by hand, by key. */
  #cards = new Map<string, boolean>();
  /** The keys of the items drawn so far; null before the thread's first drawing. */
  #seen: Set<string> | null = null;
  /** The name the agent's replies are drawn under. */
  #agentName: string | null = null;

  connectedCallback(): void {
    super.connectedCallback();
    if (installed("launcher")) {
      this.#stops.push(subscribe("launcher", RUNNING_TOPIC, (data) => {
        const launches = launchesOf({ status: 200, data });
        if (launches !== null) this.#setRunning(launches);
      }));
    }
    if (installed("cache")) {
      this.#stops.push(subscribe("cache", CLOCKS_TOPIC, (data) => {
        this.#clocks = clocksTopic(this.#clocks, data);
        this.requestUpdate();
      }));
    }
    this.#timer = setInterval(() => {
      if (document.visibilityState === "visible") this.refreshSession();
    }, EVERY_MS);
  }

  disconnectedCallback(): void {
    super.disconnectedCallback();
    for (const stop of this.#stops) stop();
    this.#stops = [];
    clearInterval(this.#timer);
    this.#head?.close();
    this.#head = null;
  }

  protected willUpdate(): void {
    if (this.route === this.#loadedFor) return;
    this.#loadedFor = this.route;
    const route = parseRoute(this.route);
    const target = route.view === "session" ? route.target : null;
    this.#head?.close();
    this.#head = null;
    this.#details = false;
    this.#spans = null;
    this.#usage = null;
    this.#operators = this.#mail = this.#named = null;
    this.#activityFrom = null;
    this.#activityReads += 1;
    this.#cards = new Map();
    this.#seen = null;
    const path = target !== null ? headPath(target) : null;
    if (path !== null) this.#head = new Feed<SessionAnswer>(() => api("sessions", path), parseSession, () => this.requestUpdate());
    this.#byHand = null;
    if (path !== null && target !== null && target.harness === "claude" && installed("launcher")) {
      void this.#readLaunched(this.route, target.session);
    }
    this.openSession(target);
  }

  /** Reads the session's routes again, and every other module's read for it. */
  protected refreshSession(): void {
    super.refreshSession();
    void this.#head?.refresh();
    const target = this.target;
    if (target === null || target.agent !== null) return;
    const route = this.route;
    const still = (): boolean => this.isConnected && this.route === route;
    if (installed("comms")) {
      void api("comms", nameOfPath(target.session)).then((answer) => {
        if (!still()) return;
        this.#spans = answer.status === 200 ? parseSpans(answer.data) : null;
        void this.#readActivity();
        this.requestUpdate();
      });
    }
    if (installed("usage")) {
      void api("usage", usagePath(target.harness, target.session)).then((answer) => {
        if (!still()) return;
        this.#usage = answer.status === 200 ? parseUsage(answer.data) : null;
        this.requestUpdate();
      });
    }
    if (installed("launcher")) {
      void api("launcher", RUNNING_PATH).then((answer) => {
        if (!still()) return;
        this.#setRunning(launchesOf(answer));
      });
    }
    if (installed("cache")) {
      void api("cache", CLOCKS_PATH).then((answer) => {
        if (!still()) return;
        this.#clocks = clocksRead(answer, Date.now() / 1000);
        this.requestUpdate();
      });
    }
  }

  protected loaded(): void {
    const from = loadedFrom(this.loadedRows);
    if (from === null || !this.#spans?.length) return;
    if (this.#activityFrom === null || from < this.#activityFrom) void this.#readActivity();
  }

  /** Reads comms' mail and rounds' events for each span the session held its name in,
   * back to the oldest record read. A session with no name has none of them. */
  async #readActivity(): Promise<void> {
    const spans = this.#spans;
    const from = loadedFrom(this.loadedRows);
    const read = ++this.#activityReads;
    if (spans === null || spans.length === 0 || from === null) {
      this.#operators = this.#mail = this.#named = null;
      this.#activityFrom = null;
      return;
    }
    this.#activityFrom = from;
    const route = this.route;
    const still = (): boolean => this.isConnected && this.route === route && this.#activityReads === read;
    const reads = spans.flatMap((span) => {
      const bounds = spanBounds(span, from);
      return bounds !== null ? [{ span, bounds }] : [];
    });
    const jobs: Promise<void>[] = [];
    if (installed("comms")) {
      jobs.push((async () => {
        const since = new Map<string, number>();
        for (const { span, bounds } of reads) {
          since.set(span.qualified, Math.min(since.get(span.qualified) ?? Infinity, bounds.since));
        }
        const [state, ...found] = await Promise.all([
          api("comms", MAIL_STATE_PATH),
          ...[...since].map(([name, at]) => this.#mailOf(name, at)),
        ]);
        if (!still()) return;
        const names = [...since.keys()];
        this.#operators = state.status === 200 ? parseOperators(state.data) : null;
        this.#mail = this.#operators === null ? null : reads.flatMap(({ span }) => {
          const messages = found[names.indexOf(span.qualified)];
          return messages !== null ? [{ span, messages }] : [];
        });
      })());
    }
    if (installed("rounds")) {
      jobs.push((async () => {
        const answers = await Promise.all(reads.map(({ span, bounds }) =>
          api("rounds", namedPath(span.qualified, bounds.since, bounds.until))));
        if (!still()) return;
        this.#named = reads.flatMap(({ span }, index) => {
          const answer = answers[index];
          const named = answer.status === 200 ? parseNamed(answer.data) : null;
          return named !== null ? [{ span, named }] : [];
        });
      })());
    }
    await Promise.all(jobs);
    if (still()) this.requestUpdate();
  }

  /** Every message by or to `name` back to `since`, oldest first, paged through comms'
   * thread at most `MAIL_PAGES` deep; null when a read fails. */
  async #mailOf(name: string, since: number): Promise<Mail[] | null> {
    const all: Mail[] = [];
    let before: string | null = null;
    for (let page = 0; page < MAIL_PAGES; page += 1) {
      const answer = await api("comms", mailPath(name, before));
      const value = answer.status === 200 ? parseMailPage(answer.data) : null;
      if (value === null) return null;
      all.unshift(...value.messages);
      const oldest = value.messages[0];
      if (!value.more || oldest === undefined || oldest.at < since) break;
      before = oldest.message_id;
    }
    return all;
  }

  #setRunning(sessions: Launch[] | null): void {
    this.#running = sessions;
    this.requestUpdate();
  }

  async #readLaunched(route: string, session: string): Promise<void> {
    const answer = await api("launcher", statePath(session));
    if (!this.isConnected || this.route !== route) return;
    this.#byHand = { route, yes: notLaunched(answer) };
    this.requestUpdate();
  }

  protected startLine(target: Target): string | null {
    const byHand = this.#byHand !== null && this.#byHand.route === this.route && this.#byHand.yes;
    return startedLine(target, this.#head?.value ?? null, byHand);
  }

  protected pick(entry: EntryView): void {
    navigate("sessions", entry.route + location.search);
  }

  protected openParent(parent: Target): void {
    navigate("sessions", routeOf(parent) + location.search);
  }

  /** The running launch that holds the route's session, or null. */
  #launch(target: Target): Launch | null {
    return target.agent === null ? launchOf(this.#running, target.harness, target.session) : null;
  }

  protected updated(): void {
    this.#placeBlocks();
    const target = this.target;
    const host = this.renderRoot.querySelector('[data-part="state"]');
    const launch = target !== null ? this.#launch(target) : null;
    const session = launch?.session_id ?? null;
    if (host === null || session === this.#stateFor) return;
    host.replaceChildren();
    this.#stateFor = session;
    if (session !== null) void place(host, "launcher", "state", { session });
  }

  /** Places each owner's block the thread holds a host for and has not placed yet. */
  #placeBlocks(): void {
    for (const host of this.renderRoot.querySelectorAll<HTMLElement>("[data-place]:not([data-placed])")) {
      host.dataset.placed = "true";
      const [module, name] = (host.dataset.place ?? "").split(":");
      let attrs: Record<string, string> = {};
      try {
        attrs = JSON.parse(host.dataset.attrs ?? "{}") as Record<string, string>;
      } catch {
        continue;
      }
      void place(host, module, name, attrs);
    }
  }

  // -- the thread ----------------------------------------------------------------------------

  /** The levels each kind is drawn at. */
  protected get levels(): Readonly<Record<Kind, Level>> {
    return DEFAULT_LEVELS;
  }

  protected renderRecords(shown: Pages, rows: readonly Row[]): unknown {
    if (!this.#threading) return super.renderRecords(shown, rows);
    const operators = new Set(this.#operators ?? []);
    const items = threadOf({
      rows, items: shown.items, atStart: shown.startLine !== null, startHooks: startHooksOf(this.#head?.value ?? null),
      mail: this.#mail, operators, named: this.#named, subagents: this.listed?.entries ?? null,
    });
    const levels = this.levels;
    const drawn = items.filter((item) => {
      const kind = kindOf(item);
      return kind === null || levels[kind] !== "hidden";
    });
    const seen = this.#seen;
    const fresh = (key: string): boolean => seen !== null && !seen.has(key);
    this.#seen = new Set([...(seen ?? []), ...items.map((item) => item.key)]);
    return html`<ol class="thread" data-part="records" aria-label="The thread, oldest first">
      ${repeat(drawn, (item) => item.key, (item) => this.#threadItem(item, levels, operators, fresh(item.key)))}</ol>`;
  }

  #open(key: string, start: boolean): boolean {
    return this.#cards.get(key) ?? start;
  }

  #toggleCard(key: string, start: boolean): void {
    this.#cards.set(key, !this.#open(key, start));
    this.requestUpdate();
  }

  /** One item of a kind: its one line at `minimal`, else its card, bordered in its kind's
   * colour, whose head opens its body. */
  #kindItem(item: ThreadItem, kind: Kind, level: Level, fresh: boolean, sum: unknown, at: number | null,
            body: () => unknown, start = false) {
    const mark = html`<span class="mk" data-m=${kind} aria-hidden="true"></span>`;
    const time = at !== null ? html`<span class="t">${LOCAL.clock(at)}</span>` : nothing;
    if (level === "minimal") {
      return html`<li class=${fresh ? "act fresh" : "act"} data-kind=${kind} data-level="minimal" data-key=${item.key}
        ><div class="mini">${mark}<span class="kl">${KIND_WORDS[kind]}</span><span class="tx">${sum}</span>${time}</div></li>`;
    }
    const open = this.#open(item.key, start);
    return html`<li class=${fresh ? "act fresh" : "act"} data-kind=${kind} data-level="shown" data-key=${item.key}
      ><div class="card">
        <button type="button" class="card-head" aria-expanded=${open ? "true" : "false"}
          @click=${() => this.#toggleCard(item.key, start)}><span class="k"><span class="ar" aria-hidden="true">${open ? "▾" : "▸"}</span>${
          mark}${KIND_NAMES[kind]}</span><span class="sum">${sum}</span>${time}</button>
        ${open ? html`<div class="card-body">${body()}</div>` : nothing}
      </div></li>`;
  }

  #threadItem(item: ThreadItem, levels: Readonly<Record<Kind, Level>>, operators: ReadonlySet<string>, fresh: boolean) {
    switch (item.type) {
      case "record":
        return this.renderItem(item.item, item.who === "you" ? "You" : item.who === "agent" ? this.#agentName : null);
      case "tools": {
        const open = this.#open(item.key, false);
        return html`<li class="tools" data-kind="tools" data-key=${item.key}>
          <button type="button" class="link fold" aria-expanded=${open ? "true" : "false"}
            @click=${() => this.#toggleCard(item.key, false)}>${toolsWords(item.calls, item.items.length)}</button>
          <ol ?hidden=${!open}>${item.items.map((one) => this.renderItem(one))}</ol></li>`;
      }
      case "hook": {
        const row = item.row;
        return this.#kindItem(item, "hook", levels.hook, fresh, this.#hookSum(row), item.at, () => html`
          <dl><dt>Event</dt><dd>${row.event ?? "not said"}</dd>${row.label !== null && row.label !== undefined
            ? html`<dt>Label</dt><dd>${row.label}</dd>` : nothing}</dl>
          ${this.#exact(row.text ?? null, row.text_bytes ?? null, row.truncated === true)}`);
      }
      case "delivered":
        return this.#kindItem(item, "hook", levels.hook, fresh, `delivered between turns: ${firstLine(this.#text(item.item))}`,
                              item.at, () => this.#exact(this.#text(item.item), item.item.type === "message"
                                ? item.item.row.text_bytes ?? null : null, false));
      case "start":
        return this.#kindItem(item, "hook", levels.hook, fresh, startWords(item.hooks), item.at, () => html`
          <ul class="inj">${item.hooks.map((hook) => html`<li><details><summary>${hookWords(hook)}</summary>
            ${this.#exact(hook.text, hook.text_bytes, hook.truncated)}</details></li>`)}</ul>`);
      case "mail": {
        const mail = item.mail;
        const sum = item.kind === "foryou" ? `${mail.author} wrote to you: ${firstLine(mail.text)}`
          : `${mail.author} messaged ${toWords(mail, operators)}`;
        return this.#kindItem(item, item.kind, levels[item.kind], fresh, sum, mail.at, () => html`
          <dl><dt>From</dt><dd>${mail.author}</dd><dt>To</dt><dd>${toWords(mail, operators)}</dd>${mail.posture !== null
            ? html`<dt>Posture</dt><dd>${mail.posture}</dd>` : nothing}<dt>Id</dt><dd><code>${mail.message_id}</code></dd></dl>
          <p class="text box">${mail.text ?? "(hidden)"}</p>`);
      }
      case "yours":
        return html`<li class="msg" data-kind="yours" data-role="you" data-key=${item.key}>
          <div class="who"><span>You</span><span class="tag">to ${item.name}</span><span class="t">${LOCAL.clock(item.at)}</span></div>
          <p class="text" data-line="text">${item.mail.text ?? "(hidden)"}</p>
          <p class="dim" data-line="delivery">${deliveryWords(item.mail, item.name)}</p></li>`;
      case "round": {
        const event = item.event;
        return this.#kindItem(item, "round", levels.round, fresh, roundWords(event), event.at, () => html`
          <div class="placed" data-place="rounds:round" data-attrs=${JSON.stringify(
            event.stage !== null ? { round: event.round, stage: event.stage } : { round: event.round })}></div>`, item.newest);
      }
      case "question":
        return html`<li class="ask" data-kind="question" data-key=${item.key}>
          <div class="placed" data-place="rounds:answers"
            data-attrs=${JSON.stringify({ question: `${item.question.holder}/${item.question.id}` })}></div></li>`;
      case "bg": {
        const agent = item.agent;
        return this.#kindItem(item, "bg", levels.bg, fresh, bgWords(agent, item.ended), item.at, () => html`
          ${typeof agent.description === "string" && agent.description !== "" ? html`<p>${agent.description}</p>` : nothing}
          <p><a href=${`/m/sessions/${agent.route}`} data-action="subagent" @click=${(event: MouseEvent) => {
            if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
            event.preventDefault();
            navigate("sessions", agent.route + location.search);
          }}>Open its transcript</a></p>`);
      }
    }
  }

  #hookSum(row: Row) {
    const words = hookWords(row);
    return row.outcome === "refused" ? html`<strong class="word">${words}</strong>` : words;
  }

  #text(item: Item): string | null {
    return item.type === "message" ? textView(item.row, true).shown : null;
  }

  /** A hook's or a message's exact text, with its size in bytes. */
  #exact(text: string | null, bytes: number | null, cut: boolean) {
    return html`${bytes !== null ? html`<p class="dim">Exact text · ${fmtBytes(bytes)}${cut ? " · cut where the page server cut it" : ""}</p>`
      : nothing}<pre class="box">${text ?? "(hidden)"}</pre>`;
  }

  async #copy(key: string, text: string): Promise<void> {
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      return;
    }
    this.#copied = key;
    this.requestUpdate();
    setTimeout(() => {
      if (this.#copied !== key) return;
      this.#copied = null;
      this.requestUpdate();
    }, 1500);
  }

  render() {
    const target = this.target;
    if (target === null) return nothing;
    const feed = this.windowFeed;
    const status = openedStatus(feed);
    if (this.sessionGone || feed === null || status?.state === "gone") {
      return html`<p class="st" data-line="gone" role="status">${status?.line ?? "sessions is no longer installed."}</p>`;
    }
    const plain = headView(target, this.#head);
    const answer = feed.value;
    const sessionAnswer = plain.mode === "lines" ? this.#head?.value ?? null : null;
    const launch = this.#launch(target);
    const fields = answer === null ? null
      : plain.mode === "plain" ? headerFields(answer)
      : plain.mode === "lines" && this.#details ? detailFields(answer, plain.home) : null;
    const back = (event: MouseEvent): void => {
      if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      navigate("sessions", plain.back.route + location.search);
    };
    let name: string | null = null;
    let where: string | null = null;
    let facts = nothing as unknown;
    let tools = nothing as unknown;
    if (sessionAnswer !== null) {
      const today = sessionAnswer.today;
      const when = (at: number): string => timeWords(at, today, today);
      const head = headOf({ answer: sessionAnswer, spans: this.#spans, launch, usage: this.#usage },
                          rowName(sessionAnswer, today));
      name = head.name;
      where = head.where;
      const clocks = this.#clocks;
      const cache = cacheOf(launch, clocks !== null ? clockOf(clocks, target) : null,
                            clocks !== null ? serverNow(clocks, Date.now() / 1000) : Date.now() / 1000, when);
      facts = html`<dl class="facts" data-part="facts">
        <dt>Session</dt><dd><span data-line="session">${head.session}</span>${head.usage !== null
          ? html`<span class="d" data-line="usage"> · ${head.usage}</span>` : nothing}</dd>
        ${cache !== null ? html`<dt>Cache</dt><dd data-line="cache">${cache.value}${cache.tail !== null
          ? html` <span class="d">· ${cache.tail}</span>` : nothing}</dd>` : nothing}
      </dl>`;
      const resume = launch === null && sessionAnswer.resume !== null && sessionAnswer.resume.command !== ""
        ? sessionAnswer.resume : null;
      const copy = (what: string, text: string, words: string) => html`<button type="button"
        data-action=${`copy-${what}`} @click=${() => void this.#copy(what, text)}>${this.#copied === what ? COPIED : words}</button>`;
      tools = html`<div class="tools" data-part="tools">
        <button type="button" data-action="details" aria-expanded=${this.#details ? "true" : "false"} @click=${() => {
          this.#details = !this.#details;
          this.requestUpdate();
        }}>${plain.details}</button>
        ${copy("id", target.session, COPY_ID)}
        ${resume !== null ? html`<span class="resume" data-line="resume"><span>${RESUME}</span><code>${resume.command}</code>${
          resume.folder !== null ? html`<span class="d" data-line="resume-where">run it in ${folderWords(resume.folder, sessionAnswer.home)}</span>`
          : nothing}${copy("resume", resume.command, COPY)}</span>` : nothing}
      </div>`;
    }
    this.#threading = sessionAnswer !== null && target.agent === null;
    this.#agentName = name;
    return html`<div data-part="head">
        <div class="crumb" data-line="crumb"><span class="c"><a href=${`/m/sessions/${plain.back.route}${location.search}`}
          data-action="back" @click=${back}>${plain.back.text}</a>${name !== null
          ? html`<span class="sep" aria-hidden="true">›</span><span class="nm" data-line="name">${name}</span>${where !== null
            ? html`<span class="wh" data-line="where">${where}</span>` : nothing}`
          : plain.mode === "plain" ? html`<span class="sep" aria-hidden="true">›</span><span class="nm"
            data-line="heading">${headingOf(answer, target)}</span>` : nothing}</span>
          <span data-part="state"></span>
          <button type="button" data-action="refresh" ?disabled=${feed.reading}
            @click=${() => this.refreshSession()}>${plain.refresh}</button></div>
        ${facts}${tools}
      </div>
      <section data-part="window" data-state=${windowView(feed).state}>
        ${status !== null ? html`<p class=${status.state === "waiting" ? "st dim" : "st"} data-line=${status.state}
          role="status">${status.line}</p>` : nothing}
        ${answer !== null ? this.renderTurns(target, answer, fields) : nothing}
      </section>
      ${this.renderSubagents()}`;
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, SessionThread);
