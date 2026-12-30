// <moxi-launcher-launches>: the desk's Launches section, last on Home (`home_as: "log"`).
// It draws its own full-width heading: `Launches`, how many launches were made today and
// `the newest that ended`, with `All launches` at its right while there is more to show and,
// with the sessions module installed, `Past sessions`, a link to its page. Its report to
// Home has no parts and no needs, and says `unread` while the launch log can't be read.
//
// With no press the list shows the newest launches that neither run nor start, each with
// when it was made, ui's mark of its harness, its name, its preset, harness, model and
// effort, and its state in a word; a failed one has its reason under it in the problem
// colour. The running and starting ones are the tool boxes'. An ended launch that can be
// resumed has `Resume` at the end of its line, open or not, which opens Home's box on that
// session without launching anything itself. An ended launch whose row says the reader may
// run it again has `Run again` after it, a link to the box on that launch
// (`box/again/<request id>`), which shows what will run and sends nothing before its own
// button is pressed. Each link's accessible name includes the launch's name and when it
// was made, if known. A row with no `again` draws no `Run again` and no error.
// A plain press on either link goes there with no page load; one with a modifier key leaves
// it to the browser, for a new tab. A launch known by a session id has ui's pin
// control there too, `<moxi-ui-pin>` of kind `session`, shown while the row is hovered or
// holds the focus; on the phone it draws nothing. A click on the line opens a launch: where it
// ran and its comms name, its folder, `launch <request id>`, its reason, and for a live
// launch the `state` component, red when the session needs a look. `All launches` shows
// every launch read, running ones too, and reads the next older page of the log in place.
// With no launch that ended and none addressed it draws nothing, heading included, unless
// launches run: then the heading and `No launch has ended yet.`
//
// Each launch has an address on Home, `#launch-<request id>`: the address the document
// opens with, or a later change of its hash, shows and opens that launch's row whatever its
// state and brings it into view. A launch not among the rows read is read by its id and
// shown under them. The address `#launches` brings the list's heading into view.
//
// It reads `/api/launches`, `/api/state` and `/api/sessions` each time it is connected and
// each time the document is shown again, then follows the topics `launches` and `sessions`.
// Each `/api/launches` page pairs with `/api/sessions` on the same `before`, and an
// addressed launch reads `/api/sessions?request=<id>`, joined by `request_id`;
// `/api/sessions` is read again when a row turns `running` to `ended` and
// when `launches` brings a launch the list did not hold. A failed `/api/sessions` read
// draws no `Resume` and no error. A `launches` value that leaves out a row shown now is
// read again from the route instead. What it read before stays drawn while it reads again,
// so Home moving its host (which disconnects and connects it) draws no gap. The words are
// worked out in `launches-model.ts`.
//
// Through the gateway, which doesn't reach the launch log, it reports nothing.

import { css, html, LitElement, nothing } from "lit";
import type { PropertyValues } from "lit";
import { repeat } from "lit/directives/repeat.js";
import { api, gateway, installed, navigate, place, setAddress, subscribe, times } from "/m/ui/client.js";

import { boxPath, boxRoute } from "./address-model.ts";
import { Feed, parseLaunches, parseStates } from "./feed.ts";
import { go } from "./go.ts";
import type { LaunchRow, Launches, States } from "./feed.ts";
import {
  endedFromRunning, hasMore, headWords, homeLaunch, keptOlder, launchActionLabel, listState, olderSessionsPath, onePath,
  oneSessionPath, PAGE, pastByRequest, rowReport, shownLaunches, stateWords, unseenLaunches, withoutRequests,
} from "./launches-model.ts";
import { addressOf, LIST_ADDRESS, requestOf } from "./launch-address.ts";
import type { HomeLaunch } from "./launches-model.ts";
import { dropsShown, launchesView, olderLaunchesPath, parsePasts } from "./panel.ts";
import type { LaunchesView, Past } from "./panel.ts";
import { hrefOf } from "./running-model.ts";
import type { Place } from "./running-model.ts";

const TAG = "moxi-launcher-launches";
/** The sessions module's page, which `Past sessions` links to. */
const PAST_SESSIONS: Place = { module: "sessions", route: "" };

/** Starts `to` from what `from` had read, so it draws that until its own read answers. */
function carry<V>(from: Feed<V>, to: Feed<V>): void {
  to.value = from.value;
  to.failure = from.failure;
  to.gone = from.gone;
  to.loading = from.loading;
}

export class LauncherLaunches extends LitElement {
  static styles = css`
    :host { display: block; min-width: 0; font-size: 14px; }
    * { box-sizing: border-box; }
    /* One grid for the whole list, which each row and its line take up as a subgrid, so the
       time's column is as wide as the widest time shown (a 12-hour time, a date with its
       year) and every row's name starts at the same place. */
    ul { display: grid; grid-template-columns: max-content max-content minmax(0, 9em) minmax(0, 1fr) auto auto;
         margin: 0; padding: 0; list-style: none; }
    li { display: grid; grid-column: 1 / -1; grid-template-columns: subgrid; border-bottom: 1px solid var(--moxi-border); }
    li:hover, li:focus-within { --moxi-pin-shown: 1; }
    li:first-child { border-top: 1px solid var(--moxi-border); }
    .line { display: grid; grid-column: 1 / 6; grid-template-columns: subgrid; align-items: baseline;
            width: 100%; padding: 8px 2px; border: 0; background: none; color: var(--moxi-text); font: inherit;
            text-align: left; cursor: pointer; }
    .time, .how, .word { color: var(--moxi-text-dim); }
    .time { font-variant-numeric: tabular-nums; white-space: nowrap; padding-right: 14px; }
    moxi-ui-harness { align-self: center; margin-right: 10px; }
    .name, .how { min-width: 0; overflow-wrap: anywhere; padding-right: 14px; }
    .word { white-space: nowrap; justify-self: end; }
    .word.problem, .problem { color: var(--moxi-error); }
    /* Resume and Run again at the end of the line, beside the button that opens it, so
       pressing them opens nothing. */
    .act { grid-column: 6; display: flex; align-items: center; justify-content: flex-end; gap: 8px;
           align-self: center; padding-left: 12px; }
    .act a { display: inline-flex; align-items: center; height: 26px; padding: 0 10px; border: 1px solid var(--moxi-border-strong);
             border-radius: 6px; font-size: 13px; color: var(--moxi-text); text-decoration: none; white-space: nowrap; }
    .act a:hover { background: var(--moxi-bg-raised); }
    .reason { grid-column: 3 / -1; margin: -4px 0 0; padding: 0 2px 8px; font-size: 13px; line-height: 18px; overflow-wrap: anywhere; }
    .open { grid-column: 3 / -1; display: grid; gap: 2px; padding: 0 2px 10px; font-size: 13px; line-height: 18px;
            color: var(--moxi-text-dim); min-width: 0; }
    .open p { margin: 0; overflow-wrap: anywhere; }
    .open a { color: var(--moxi-accent); text-decoration: none; }
    .open a:hover { text-decoration: underline; }
    code { font-family: var(--moxi-font-mono); font-size: 12px; overflow-wrap: anywhere; }
    .cell { display: inline-block; max-width: 100%; min-width: 0; }
    .head { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: 4px 12px;
            padding: 30px 2px 8px; }
    .ends { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 14px; }
    .ends a { color: var(--moxi-text-dim); text-decoration: none; }
    .ends a:hover { text-decoration: underline; }
    h2 { margin: 0; min-width: 0; font-size: 14px; font-weight: 600; line-height: 20px; color: var(--moxi-text); }
    .count { margin-left: 8px; font-weight: 400; color: var(--moxi-text-dim); }
    .head button { flex: none; font: inherit; color: var(--moxi-text-dim); background: none; border: 0; padding: 0;
                   margin: 0; cursor: pointer; }
    .head button:hover:not(:disabled) { text-decoration: underline; }
    .head button:disabled { color: var(--moxi-text-faint); opacity: 0.6; cursor: default; }
    .said { margin: 0; padding: 6px 0 2px; font-size: 13px; line-height: 18px; color: var(--moxi-text-dim); }
    :focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: -2px; }
    @media (max-width: 720px) {
      ul { grid-template-columns: max-content max-content minmax(0, 1fr) auto; }
      .line { grid-column: 1 / -1; row-gap: 2px; }
      .act { grid-column: 3 / -1; justify-content: flex-start; flex-wrap: wrap; padding: 0 0 8px; }
      .act moxi-ui-pin, .act:not(:has(a)) { display: none; }
      .time { padding-right: 10px; }
      moxi-ui-harness { align-self: start; margin-top: 0; }
      .how { grid-row: 2; grid-column: 3 / -1; padding-right: 0; font-size: 13px; white-space: normal;
             overflow-wrap: anywhere; }
    }
  `;

  static properties = {
    older: { state: true },
    all: { state: true },
    more: { state: true },
    reading: { state: true },
    opened: { state: true },
    sought: { state: true },
    pasts: { state: true },
  };

  /** The older pages read after the newest, oldest last, after the rows the newest page
   * has lost since they were read. */
  older: LaunchRow[] = [];
  /** `All launches` was pressed: every launch read is shown. */
  all = false;
  /** The last page read was a full one, so an older page may hold more. */
  more = false;
  /** An older page is being read. */
  reading = false;
  /** The launches shown opened, by request id. */
  opened: ReadonlySet<string> = new Set();
  /** The launch the address names: its request id, its row once read by its id when it is
   * not among the rows, and whether that read found none. */
  sought: { request: string; row: LaunchRow | null; missing: boolean } | null = null;
  /** Past-session entries joined by request id from `/api/sessions`. */
  pasts: ReadonlyMap<string, Past> = new Map();
  #launches: Feed<Launches> | null = null;
  #states: Feed<States> | null = null;
  /** The feeds of the last connection, whose values the next one starts from. */
  #before: [Feed<Launches>, Feed<States>] | null = null;
  #stops: Array<() => void> = [];
  #told = "";
  /** The newest page as last read, to find the rows a later read of it lost. */
  #newest: LaunchRow[] = [];
  /** Whether the newest page has been read at least once. */
  #newestRead = false;
  /** Request ids the list has already held, to spot newly arrived launches. */
  #seen: Set<string> = new Set();
  /** Each launch's last observed state word, to spot `running` turning `ended`. */
  #words: Map<string, string> = new Map();
  /** Counts newest-page `/api/sessions` reads so an older answer is dropped. */
  #newestPastAsked = 0;
  /** Counts per-request `/api/sessions?request=` reads so an older answer is dropped. */
  #onePastAsked: Map<string, number> = new Map();
  /** A read of the sought launch by its id is under way. */
  #finding = false;
  /** The launch whose row is to be brought into view once it is drawn. */
  #scrollTo: string | null = null;
  /** Whether the next draw brings the list's heading into view, for `#launches`. */
  #scrollToList = false;
  /** `#bring` looks again at the next frame. */
  #looking = false;
  #shown = (): void => {
    if (document.visibilityState !== "visible") return;
    void this.#launches?.refresh();
    void this.#states?.refresh();
    void this.#readNewestSessions();
  };
  #addressed = (): void => {
    if (location.hash !== LIST_ADDRESS) {
      this.#seek(requestOf(location.hash));
      return;
    }
    this.#scrollToList = true;
    this.requestUpdate();
  };

  connectedCallback(): void {
    super.connectedCallback();
    if (gateway()) {
      this.#tell();
      return;
    }
    const launches = new Feed<Launches>(() => api("launcher", "api/launches"), parseLaunches, () => this.#read());
    const states = new Feed<States>(() => api("launcher", "api/state"), parseStates, () => this.#onStates());
    if (this.#before !== null) {
      carry(this.#before[0], launches);
      carry(this.#before[1], states);
    }
    this.#launches = launches;
    this.#states = states;
    void this.#readNewestSessions();
    void launches.refresh().then(() => {
      if (this.#launches !== launches) return;
      this.#stops.push(subscribe("launcher", "launches", (data) => {
        if (dropsShown(launches.value, parseLaunches(data))) void launches.refresh();
        else launches.topic(data);
      }));
    });
    void states.refresh().then(() => {
      if (this.#states !== states) return;
      this.#stops.push(subscribe("launcher", "sessions", (data) => states.topic(data)));
    });
    document.addEventListener("visibilitychange", this.#shown);
    addEventListener("hashchange", this.#addressed);
    this.#addressed();
  }

  disconnectedCallback(): void {
    super.disconnectedCallback();
    this.#launches?.close();
    this.#states?.close();
    if (this.#launches !== null && this.#states !== null) this.#before = [this.#launches, this.#states];
    this.#launches = null;
    this.#states = null;
    for (const stop of this.#stops) stop();
    this.#stops = [];
    document.removeEventListener("visibilitychange", this.#shown);
    removeEventListener("hashchange", this.#addressed);
  }

  /** After a read of the newest page: whether an older page may hold more, unless one has
   * been read already; once `All launches` was pressed, the rows the newest page lost kept
   * among the older; `/api/sessions` read again when a launch the list didn't hold arrives;
   * and the launch the address names looked for. */
  #read(): void {
    const value = this.#launches?.value;
    if (value?.state === "up") {
      if (this.older.length === 0) this.more = value.launches.length >= PAGE;
      if (this.all) this.older = keptOlder(this.#newest, value.launches, this.older);
      const fresh = this.#newestRead ? unseenLaunches(this.#seen, value.launches) : [];
      for (const row of value.launches) this.#seen.add(row.request_id);
      this.#newestRead = true;
      this.#newest = value.launches;
      if (fresh.length > 0) this.#onNewLaunches(fresh);
    }
    this.#syncWords();
    this.requestUpdate();
    const sought = this.sought;
    if (sought !== null && sought.row === null && !sought.missing) this.#find(sought.request);
  }

  #onStates(): void {
    this.#syncWords();
    this.requestUpdate();
  }

  /** Re-reads `/api/sessions` when any launch's word turns from `running` to `ended`. */
  #syncWords(): void {
    const view = this.#view();
    if (view === null) return;
    const ended = endedFromRunning(this.#words, view.rows);
    this.#words = stateWords(view.rows, this.#words);
    if (ended.length === 0) return;
    const newestIds = new Set(this.#newest.map((row) => row.request_id));
    let newestEnded = false;
    for (const request of ended) {
      if (newestIds.has(request)) newestEnded = true;
      else void this.#readOneSession(request);
    }
    if (newestEnded) void this.#readNewestSessions();
  }

  /** Re-reads `/api/sessions` when new launches arrive; a resume also updates the launch it
   * resumed when that launch sits off the newest page. */
  #onNewLaunches(fresh: readonly LaunchRow[]): void {
    void this.#readNewestSessions();
    const newestIds = new Set(this.#newest.map((row) => row.request_id));
    for (const row of fresh) {
      const resumed = row.resume_of;
      if (resumed !== null && !newestIds.has(resumed)
          && (this.pasts.has(resumed) || this.older.some((item) => item.request_id === resumed)
              || this.sought?.request === resumed)) {
        void this.#readOneSession(resumed);
      }
    }
  }

  /** Reads the newest page of `/api/sessions`; a failed read draws no `Resume` and no error. */
  async #readNewestSessions(): Promise<void> {
    const mine = ++this.#newestPastAsked;
    const answer = await api("launcher", "api/sessions");
    if (!this.isConnected || mine !== this.#newestPastAsked) return;
    const parsed = answer.status === 200 ? parsePasts(answer.data) : null;
    if (parsed?.state === "up") {
      this.pasts = pastByRequest(parsed.sessions, this.pasts);
    } else {
      this.pasts = withoutRequests(this.pasts, this.#newest.map((row) => row.request_id));
    }
  }

  /** Reads one launch's `/api/sessions` entry; a failed read draws no `Resume` and no error. */
  async #readOneSession(request: string): Promise<void> {
    const mine = (this.#onePastAsked.get(request) ?? 0) + 1;
    this.#onePastAsked.set(request, mine);
    const answer = await api("launcher", oneSessionPath(request));
    if (!this.isConnected || this.#onePastAsked.get(request) !== mine) return;
    const parsed = answer.status === 200 ? parsePasts(answer.data) : null;
    if (parsed?.state === "up") {
      this.pasts = pastByRequest(parsed.sessions, this.pasts);
    } else {
      this.pasts = withoutRequests(this.pasts, [request]);
    }
  }

  /** The rows read: the newest page and the older pages after it. */
  #rows(): LaunchRow[] {
    const value = this.#launches?.value;
    return [...(value?.state === "up" ? value.launches : []), ...this.older];
  }

  #view(): LaunchesView | null {
    const launches = this.#launches;
    if (launches === null) return null;
    const sought = this.sought?.row ?? null;
    return launchesView(launches, this.#states, times, new Set(), sought === null ? this.older : [...this.older, sought]);
  }

  /** Opens the launch an address names and brings it into view. */
  #seek(request: string | null): void {
    if (request === null) return;
    this.#scrollTo = request;
    this.opened = new Set([...this.opened, request]);
    if (this.sought?.request === request) return;
    this.sought = { request, row: null, missing: false };
    this.#find(request);
  }

  /** Reads the sought launch and its `/api/sessions` entry by id when the rows read don't
   * hold it, once the newest page has been read. */
  #find(request: string): void {
    if (this.#finding || this.#launches === null || this.#launches.value === null) return;
    if (this.#rows().some((row) => row.request_id === request)) return;
    this.#finding = true;
    const mine = (this.#onePastAsked.get(request) ?? 0) + 1;
    this.#onePastAsked.set(request, mine);
    void Promise.all([api("launcher", onePath(request)), api("launcher", oneSessionPath(request))])
      .then(([answer, pastAnswer]) => {
        this.#finding = false;
        if (!this.isConnected) return;
        if (this.#onePastAsked.get(request) === mine) {
          const parsed = pastAnswer.status === 200 ? parsePasts(pastAnswer.data) : null;
          if (parsed?.state === "up") {
            this.pasts = pastByRequest(parsed.sessions, this.pasts);
          } else {
            this.pasts = withoutRequests(this.pasts, [request]);
          }
        }
        const now = this.sought;
        if (now?.request !== request) {
          if (now !== null && now.row === null && !now.missing) this.#find(now.request);
          return;
        }
        const value = answer.status === 200 ? parseLaunches(answer.data) : null;
        if (value?.state !== "up") return;
        const row = value.launches.find((item) => item.request_id === request) ?? null;
        if (row !== null) this.#seen.add(row.request_id);
        this.sought = { request, row, missing: row === null };
        this.#syncWords();
      });
  }

  async #readOlder(): Promise<void> {
    const view = this.#view();
    if (view === null || this.reading) return;
    this.all = true;
    if (!this.more) return;
    const rows = this.#rows();
    const path = olderLaunchesPath(rows);
    const pastPath = olderSessionsPath(rows);
    if (path === null) {
      this.more = false;
      return;
    }
    this.reading = true;
    const [answer, pastAnswer] = await Promise.all([
      api("launcher", path),
      pastPath === null ? Promise.resolve(null) : api("launcher", pastPath),
    ]);
    this.reading = false;
    if (!this.isConnected) return;
    const page = answer.status === 200 ? parseLaunches(answer.data) : null;
    if (page?.state !== "up") return;
    for (const row of page.launches) this.#seen.add(row.request_id);
    this.older = [...this.older, ...page.launches];
    this.more = page.launches.length >= PAGE;
    const pastPage = pastAnswer !== null && pastAnswer.status === 200 ? parsePasts(pastAnswer.data) : null;
    if (pastPage?.state === "up") this.pasts = pastByRequest(pastPage.sessions, this.pasts);
    this.#syncWords();
  }

  #toggle(request: string): void {
    const opened = new Set(this.opened);
    if (!opened.delete(request)) opened.add(request);
    this.opened = opened;
  }

  #resume(event: MouseEvent, session: string): void {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    navigate("ui", boxRoute("resume", session));
  }

  #again(event: MouseEvent, request: string): void {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    navigate("ui", boxRoute("again", request));
  }

  /** Tells Home the row's line, when it changed. */
  #tell(): void {
    const view = gateway() ? null : this.#view();
    const report = view === null ? null : rowReport(view);
    const said = JSON.stringify(report);
    if (said === this.#told) return;
    this.#told = said;
    this.dispatchEvent(new CustomEvent("moxi-home-row", { detail: report, bubbles: true, composed: true }));
  }

  protected updated(changed: PropertyValues<this>): void {
    super.updated(changed);
    this.#tell();
    for (const cell of this.renderRoot.querySelectorAll<HTMLElement>(".cell")) {
      const session = cell.dataset.session ?? "";
      if (!session || cell.dataset.placed === session) continue;
      cell.dataset.placed = session;
      place(cell, "launcher", "state", { session }).catch(() => null);
    }
    this.#bring();
  }

  /** Brings what the address names into view once it is drawn and shown. Home keeps the
   * section unseen while those above it fill in; until it shows, each frame looks again. */
  #bring(): void {
    if (this.#scrollTo === null && !this.#scrollToList) return;
    if (getComputedStyle(this).visibility === "hidden") {
      if (this.#looking) return;
      this.#looking = true;
      requestAnimationFrame(() => {
        this.#looking = false;
        if (this.isConnected) this.#bring();
      });
      return;
    }
    const head = this.#scrollToList ? this.renderRoot.querySelector<HTMLElement>(".head") : null;
    if (head !== null) {
      this.#scrollToList = false;
      head.scrollIntoView({ block: "start" });
    }
    const request = this.#scrollTo;
    if (request === null) return;
    const line = [...this.renderRoot.querySelectorAll<HTMLElement>("li[data-request]")]
      .find((node) => node.dataset.request === request);
    if (line === undefined) return;
    this.#scrollTo = null;
    line.scrollIntoView({ block: "center" });
    line.querySelector<HTMLElement>("button.line")?.focus({ preventScroll: true });
  }

  render() {
    const view = this.#view();
    if (view === null || view.state === "gone" || view.state === "loading") return nothing;
    const now = Date.now() / 1000;
    const kept = new Set(this.sought === null ? [] : [this.sought.request]);
    const sought = this.sought;
    const missing = sought?.missing && !view.rows.some((row) => row.request === sought.request) ? sought.request : null;
    const shows = view.state === "error" ? "list" : listState(view, this.all, kept);
    if (shows === "nothing" && missing === null && view.state === "up") return nothing;
    const sessions = installed("sessions");
    const head = html`<div class="head"><h2>Launches${view.state === "error" ? nothing
      : html`<span class="count" data-line="count">${headWords(view, this.all, this.more, times, now)}</span>`}</h2>${
      hasMore(view, this.all, this.more) || sessions ? html`<span class="ends">${hasMore(view, this.all, this.more)
        ? html`<button type="button" data-act="all" ?disabled=${this.reading}
            @click=${() => void this.#readOlder()}>All launches</button>` : nothing}${sessions
        ? html`<a href=${hrefOf(PAST_SESSIONS)} data-act="past"
            @click=${(event: MouseEvent) => this.#past(event)}>Past sessions</a>` : nothing}</span>` : nothing}</div>`;
    if (view.state === "error") {
      return html`${head}<p class="said problem" data-line="error">The launch log could not be read: ${view.detail}</p>`;
    }
    const rows = shownLaunches(view, this.all, kept).map((item) => homeLaunch(item, times, now, this.pasts));
    return html`${head}
      ${view.state === "failed"
        ? html`<p class="said problem" data-line="failed" title=${view.detail ?? nothing}>Can't reach the launcher's page server.</p>`
        : nothing}
      ${rows.length ? html`<ul>${repeat(rows, (row) => row.request, (row) => this.#row(row))}</ul>` : nothing}
      ${shows === "none" && rows.length === 0
        ? html`<p class="said" data-line="none">No launch has ended yet.</p>` : nothing}
      ${missing === null ? nothing
        : html`<p class="said" data-line="missing">No launch ${missing} is in the launch log yet.</p>`}`;
  }

  #past(event: MouseEvent): void {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    go(PAST_SESSIONS, { navigate, setAddress });
  }

  #row(row: HomeLaunch) {
    const open = this.opened.has(row.request);
    return html`<li data-request=${row.request} data-address=${addressOf(row.request)} data-open=${String(open)}>
      <button type="button" class="line" aria-expanded=${open ? "true" : "false"} @click=${() => this.#toggle(row.request)}>
        <span class="time" title=${row.fullTime !== row.time ? row.fullTime : nothing}>${row.time}</span><moxi-ui-harness
          name=${row.harness} label=${row.harnessName}
          model=${row.model ?? nothing}></moxi-ui-harness><span class="name" title=${row.title}>${row.name}</span><span
          class="how">${row.how}</span><span
          class=${row.failed ? "word problem" : "word"} data-field="state">${row.word}</span>
      </button>${row.resume || row.again || row.pin ? html`<span class="act">${row.resume ? html`<a
          href=${boxPath("resume", row.resume)} data-act="resume" aria-label=${launchActionLabel("Resume", row)}
          @click=${(event: MouseEvent) => this.#resume(event, row.resume as string)}>Resume</a>` : nothing}${row.again
          ? html`<a href=${boxPath("again", row.again)} data-act="again" aria-label=${launchActionLabel("Run again", row)}
          @click=${(event: MouseEvent) => this.#again(event, row.again as string)}>Run again</a>` : nothing}${row.pin
          ? html`<moxi-ui-pin kind="session" key=${row.pin} label=${row.name}></moxi-ui-pin>` : nothing}</span>` : nothing}
      ${row.failed && row.reason && !open ? html`<p class="reason problem" data-field="reason">${row.reason}</p>` : nothing}
      ${open ? html`<div class="open">
        ${row.where ? html`<p data-field="where">${row.where}</p>` : nothing}
        <p><code data-field="cwd">${row.cwd}</code></p>
        <p data-field="request">launch ${row.request}</p>
        ${row.reason ? html`<p class=${row.failed ? "problem" : ""} data-field="reason">${row.reason}</p>` : nothing}
        ${row.session ? html`<p><span class="cell" data-session=${row.session}></span></p>` : nothing}
      </div>` : nothing}
    </li>`;
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, LauncherLaunches);
