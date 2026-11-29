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

import { css, html, nothing } from "lit";
import { api, installed, navigate, place, subscribe } from "/m/ui/client.js";

import { clockOf, clocksRead, clocksTopic, CLOCKS_PATH, CLOCKS_TOPIC, serverNow } from "./clocks.ts";
import type { Clocks } from "./clocks.ts";
import { Feed } from "./feed.ts";
import { parseSession } from "./list-feed.ts";
import type { SessionAnswer } from "./list-feed.ts";
import { folderWords, rowName, timeWords } from "./list.ts";
import { COPIED, COPY, COPY_ID, openedStatus, RESUME } from "./opened.ts";
import { notLaunched, RUNNING_PATH, RUNNING_TOPIC, statePath } from "./running.ts";
import { BASE, VIEW } from "./styles.ts";
import { cacheOf, headOf, launchesOf, launchOf, nameOfPath, parseSpans, parseUsage, usagePath } from "./thread.ts";
import type { Launch, Span, UsageFacts } from "./thread.ts";
import { detailFields, headPath, headView, startedLine } from "./transcript.ts";
import { SessionView } from "./view.ts";
import { headerFields, headingOf, parseRoute, routeOf, windowView } from "./views.ts";
import type { EntryView, Target } from "./views.ts";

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
    const target = this.target;
    const host = this.renderRoot.querySelector('[data-part="state"]');
    const launch = target !== null ? this.#launch(target) : null;
    const session = launch?.session_id ?? null;
    if (host === null || session === this.#stateFor) return;
    host.replaceChildren();
    this.#stateFor = session;
    if (session !== null) void place(host, "launcher", "state", { session });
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
