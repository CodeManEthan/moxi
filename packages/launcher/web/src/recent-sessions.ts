// <moxi-launcher-recent-sessions>: the Recent sessions section on Home's left side
// (`panel: "left"`), under the heading the shell draws. It lists the sessions the launcher
// launched, newest activity first, as `recent-sessions-model.ts` works them out: with no
// press the launches of the actor `/api/places` reports, with `Show all launches` every
// launch with a session. A session pinned is not repeated here.
//
// A row takes two lines: its mark, its name, which wraps and is never cut, and its last
// activity's time; then its harness, its project or folder, where it ran and its state in
// words. A live row's name opens the session where Home's `Open` goes. An ended row that can
// be resumed has `Resume`, which opens Home's box on it and sends nothing; one that can't
// says the launcher's reason. Each row carries `<moxi-ui-pin>`, which shows on hover. Under
// the rows: `Show all launches` (or `Show mine`) and `All sessions`, the Sessions page, else
// Home's Launches list. With no session: `No sessions yet. Start one from the box.`
//
// It reads `/api/places` once, then `/api/sessions` and, with comms installed, comms'
// `/api/mail-state` each time it is connected and each time the document is shown again,
// and again after launch, running, Comms roster or pin changes. It reports
// `moxi-panel-section` with `{count, needs}`, `needs` the rows that wait on
// the operator. Through the gateway, which doesn't reach the past sessions, it draws and
// reports nothing.

import { css, html, LitElement, nothing } from "lit";
import { repeat } from "lit/directives/repeat.js";
import { api, gateway, installed, navigate, pins, setAddress, subscribe, times } from "/m/ui/client.js";

import { boxPath, boxRoute } from "./address-model.ts";
import { go } from "./go.ts";
import { LIST_ADDRESS } from "./launch-address.ts";
import { parsePasts } from "./panel.ts";
import type { Past } from "./panel.ts";
import {
  askingNames, KIND, pinnedKeys, recentRows, runningRows, sectionReport, sessionsPath,
} from "./recent-sessions-model.ts";
import type { RecentRow } from "./recent-sessions-model.ts";
import { hrefOf } from "./running-model.ts";
import type { Place, RunningEntry } from "./running-model.ts";

const TAG = "moxi-launcher-recent-sessions";
/** Milliseconds after a topic's change before the section reads again. */
const AGAIN_MS = 1000;

/** A plain left click, which the page follows in place. */
function plain(event: MouseEvent): boolean {
  return event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey;
}

export class LauncherRecentSessions extends LitElement {
  static styles = css`
    :host { display: block; min-width: 0; font-size: 13px; color: var(--moxi-text); }
    * { box-sizing: border-box; }
    ul { margin: 0; padding: 0; list-style: none; }
    li { display: grid; grid-template-columns: 14px minmax(0, 1fr) auto; column-gap: 8px; row-gap: 2px;
         padding: 7px 4px; border-radius: 6px; }
    li:hover { background: var(--moxi-bg-raised); --moxi-pin-shown: 1; }
    li:focus-within { --moxi-pin-shown: 1; }
    li.ended .name, li.ended .facts { color: var(--moxi-text-dim); }
    moxi-ui-mark { align-self: center; }
    .name { min-width: 0; overflow-wrap: anywhere; font-weight: 500; line-height: 18px; color: inherit;
            text-decoration: none; }
    a.name:hover { text-decoration: underline; }
    .time { color: var(--moxi-text-dim); font-variant-numeric: tabular-nums; white-space: nowrap; line-height: 18px; }
    .first-acts, .second { display: flex; align-items: center; gap: 4px; }
    .first-acts { align-self: start; }
    .second { grid-column: 2 / -1; min-width: 0; }
    .facts { flex: 1; min-width: 0; overflow-wrap: anywhere; color: var(--moxi-text-dim); line-height: 17px; }
    .why { font-size: 12px; }
    .resume { flex: none; color: var(--moxi-text); font-size: 12px; }
    @media (pointer: coarse) {
      .resume { display: inline-flex; align-items: center; min-height: var(--moxi-control-height); }
    }
    .foot { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 4px 12px; padding: 8px 4px 2px; }
    .foot button, .foot a { font: inherit; color: var(--moxi-text-dim); background: none; border: 0; padding: 0;
                            cursor: pointer; text-decoration: none; }
    .foot button:hover, .foot a:hover { text-decoration: underline; }
    .said { margin: 0; padding: 6px 4px; color: var(--moxi-text-dim); line-height: 18px; }
    .problem { color: var(--moxi-error); }
    :focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: 1px; }
  `;

  static properties = {
    all: { state: true },
    pasts: { state: true },
    failed: { state: true },
    pinned: { state: true },
    asking: { state: true },
    running: { state: true },
  };

  /** `Show all launches` was pressed. */
  all = false;
  /** The entries last read; null before the first answer. */
  pasts: Past[] | null = null;
  /** Why the last read failed; null when it didn't. */
  failed: string | null = null;
  /** The keys of the sessions pinned. */
  pinned: ReadonlySet<string> = new Set();
  /** The comms names that wait on the operator. */
  asking: ReadonlySet<string> = new Set();
  running: ReadonlyMap<string, RunningEntry> = new Map();
  #actor: string | null = null;
  #actorRead = false;
  #asked = 0;
  #stops: Array<() => void> = [];
  #again: ReturnType<typeof setTimeout> | null = null;
  #told = "";
  #shown = (): void => {
    if (document.visibilityState === "visible") void this.#read();
  };

  connectedCallback(): void {
    super.connectedCallback();
    if (gateway()) return;
    void this.#read();
    const soon = (): void => this.#soon();
    this.#stops.push(subscribe("launcher", "launches", soon), subscribe("launcher", "sessions", soon));
    this.#stops.push(subscribe("launcher", "running", (data) => {
      this.running = runningRows(data);
      this.#soon();
    }));
    if (installed("comms")) this.#stops.push(subscribe("comms", "roster", soon));
    this.#stops.push(pins((list) => {
      const next = pinnedKeys(list);
      if (next.size === this.pinned.size && [...next].every((key) => this.pinned.has(key))) return;
      this.pinned = next;
      this.#soon();
    }));
    document.addEventListener("visibilitychange", this.#shown);
  }

  disconnectedCallback(): void {
    super.disconnectedCallback();
    for (const stop of this.#stops) stop();
    this.#stops = [];
    if (this.#again !== null) clearTimeout(this.#again);
    this.#again = null;
    document.removeEventListener("visibilitychange", this.#shown);
  }

  #soon(): void {
    if (this.#again !== null) return;
    this.#again = setTimeout(() => {
      this.#again = null;
      if (this.isConnected) void this.#read();
    }, AGAIN_MS);
  }

  /** Reads the actor once, then the sessions and the asks; an older answer is dropped. */
  async #read(): Promise<void> {
    const mine = ++this.#asked;
    if (!this.#actorRead) {
      const places = await api("launcher", "api/places");
      const actor = places.status === 200 ? (places.data as { actor?: unknown } | null)?.actor : null;
      this.#actor = typeof actor === "string" && actor ? actor : null;
      this.#actorRead = places.status === 200;
    }
    const [answer, mail] = await Promise.all([
      api("launcher", sessionsPath(this.#actor, this.all, this.pinned)),
      installed("comms") ? api("comms", "api/mail-state") : Promise.resolve(null),
    ]);
    if (!this.isConnected || mine !== this.#asked) return;
    const parsed = answer.status === 200 ? parsePasts(answer.data) : null;
    if (parsed?.state === "up") {
      this.pasts = parsed.sessions;
      this.failed = null;
    } else {
      this.failed = parsed?.detail ?? "Can't reach the launcher's page server.";
    }
    this.asking = mail !== null && mail.status === 200 ? askingNames(mail.data) : new Set();
  }

  #toggleAll(): void {
    this.all = !this.all;
    void this.#read();
  }

  #open(event: MouseEvent, place: Place): void {
    if (!plain(event)) return;
    event.preventDefault();
    go(place, { navigate, setAddress });
  }

  #resume(event: MouseEvent, session: string): void {
    if (!plain(event)) return;
    event.preventDefault();
    navigate("ui", boxRoute("resume", session));
  }

  #rows(): RecentRow[] {
    return this.pasts === null ? []
      : recentRows(this.pasts, this.pinned, times, Date.now() / 1000, this.asking, installed("sessions"), this.running);
  }

  protected updated(): void {
    if (gateway()) return;
    const report = this.pasts === null ? null : sectionReport(this.#rows());
    const said = JSON.stringify(report);
    if (report === null || said === this.#told) return;
    this.#told = said;
    this.dispatchEvent(new CustomEvent("moxi-panel-section", { detail: report, bubbles: true, composed: true }));
  }

  render() {
    if (gateway()) return nothing;
    if (this.pasts === null) {
      return this.failed === null ? nothing
        : html`<p class="said problem" data-line="failed">The past sessions could not be read: ${this.failed}</p>`;
    }
    const rows = this.#rows();
    const all: Place = installed("sessions") ? { module: "sessions", route: "" } : { module: "ui", route: LIST_ADDRESS };
    return html`
      ${this.failed === null ? nothing
        : html`<p class="said problem" data-line="failed">The past sessions could not be read again: ${this.failed}</p>`}
      ${rows.length === 0
        ? html`<p class="said" data-line="none">No sessions yet. Start one from the box.</p>`
        : html`<ul>${repeat(rows, (row) => row.key, (row) => this.#row(row))}</ul>`}
      <div class="foot">
        <button type="button" data-act="all" aria-pressed=${this.all ? "true" : "false"}
          @click=${() => this.#toggleAll()}>${this.all ? "Show mine" : "Show all launches"}</button>
        <a href=${hrefOf(all)} data-act="sessions" @click=${(event: MouseEvent) => this.#open(event, all)}>All sessions</a>
      </div>`;
  }

  #row(row: RecentRow) {
    return html`<li data-key=${row.key} data-request=${row.request} class=${row.ended ? "ended" : ""}>
      ${row.mark ? html`<moxi-ui-mark plain state=${row.mark}></moxi-ui-mark>` : html`<span></span>`}
      ${row.live
        ? html`<a class="name" href=${hrefOf(row.opens)} title=${row.title} data-field="name"
            @click=${(event: MouseEvent) => this.#open(event, row.opens)}>${row.name}</a>`
        : html`<span class="name" title=${row.title} data-field="name">${row.name}</span>`}
      <span class="first-acts"><span class="time" data-field="time">${row.time}</span><moxi-ui-pin
        kind=${KIND} key=${row.key} label=${row.name}></moxi-ui-pin></span>
      <span class="second"><moxi-ui-harness name=${row.harness}></moxi-ui-harness><span class="facts"
        data-field="facts">${row.facts}${row.why ? html` <span class="why" data-field="why">${row.why}</span>` : nothing}</span>
        ${row.resume ? html`<a class="resume" href=${boxPath("resume", row.resume)} data-act="resume"
          @click=${(event: MouseEvent) => this.#resume(event, row.resume as string)}>Resume</a>` : nothing}</span>
    </li>`;
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, LauncherRecentSessions);
