// <moxi-launcher-session-pin>: the launcher's kind of pin, `session`, keyed
// `<harness>/<session id>` (`pin_kind`). The shell places it in two ways.
//
// With `key` set it draws that session's row in Pinned: the mark and name above the
// harness, last activity time and state. An ended session stays greyed, with `Resume`
// beside the facts where it can be resumed. The link opens Home's box on that session
// and sends nothing. It sends `moxi-pin-state` whenever these change, `gone` once a read
// finds no launch that holds the session.
//
// With `find` set and no `key` it draws nothing and sends `moxi-pin-options`: the sessions
// of the newest read whose name, facts or key hold each word typed.
//
// Every block of the page shares one read: the newest `SHARED_LIMIT` launches with a session
// from `/api/sessions`, and, with comms installed, comms' `/api/mail-state`; a pinned
// session that page doesn't hold is read by its id at every refresh. The read starts with
// the first block, runs again after launch, running or Comms roster changes, and
// stops with the last block. Through the gateway, which doesn't reach the past sessions, a
// row draws its stored label, which the shell shows, and reports nothing.

import { css, html, LitElement, nothing } from "lit";
import { api, gateway, installed, navigate, subscribe, times } from "/m/ui/client.js";

import { boxPath, boxRoute } from "./address-model.ts";
import { parsePasts } from "./panel.ts";
import type { Past } from "./panel.ts";
import {
  askingNames, parseKey, pinKey, pinOptions, pinState, recentRow, runningRows, sessionRows,
} from "./recent-sessions-model.ts";
import type { RecentRow } from "./recent-sessions-model.ts";
import type { RunningEntry } from "./running-model.ts";

const TAG = "moxi-launcher-session-pin";
/** The launches with a session the shared read asks for. */
const SHARED_LIMIT = 200;
/** Milliseconds after a topic's change before the shared read runs again. */
const AGAIN_MS = 1000;

/** What every block of the page reads together. */
class Shared {
  /** The entries read, by pin key; null before the first answer. */
  rows: Map<string, Past> | null = null;
  /** The keys a read by id found no launch for. */
  gone: Set<string> = new Set();
  error = "";
  asking: ReadonlySet<string> = new Set();
  #running: ReadonlyMap<string, RunningEntry> = new Map();
  #blocks = new Map<() => void, string | null>();
  #asked = 0;
  #stops: Array<() => void> = [];
  #again: ReturnType<typeof setTimeout> | null = null;

  join(block: () => void, key: string | null): void {
    this.#blocks.set(block, key);
    if (this.#stops.length === 0) {
      const soon = (): void => this.#soon();
      this.#stops.push(subscribe("launcher", "launches", soon), subscribe("launcher", "sessions", soon));
      this.#stops.push(subscribe("launcher", "running", (data) => {
        this.#running = runningRows(data);
        this.#soon();
      }));
      if (installed("comms")) this.#stops.push(subscribe("comms", "roster", soon));
      void this.read();
    } else {
      if (key !== null && !this.rows?.has(key)) this.#soon();
      block();
    }
  }

  leave(block: () => void): void {
    this.#blocks.delete(block);
    if (this.#blocks.size > 0) return;
    this.#asked += 1;
    for (const stop of this.#stops) stop();
    this.#stops = [];
    if (this.#again !== null) clearTimeout(this.#again);
    this.#again = null;
  }

  #soon(): void {
    if (this.#again !== null) return;
    this.#again = setTimeout(() => {
      this.#again = null;
      if (this.#blocks.size > 0) void this.read();
    }, AGAIN_MS);
  }

  #tell(): void {
    for (const block of this.#blocks.keys()) block();
  }

  async read(): Promise<void> {
    const mine = ++this.#asked;
    const [answer, mail] = await Promise.all([
      api("launcher", `api/sessions?limit=${SHARED_LIMIT}&with_session=true`),
      installed("comms") ? api("comms", "api/mail-state") : Promise.resolve(null),
    ]);
    if (mine !== this.#asked) return;
    const parsed = answer.status === 200 ? parsePasts(answer.data) : null;
    this.asking = mail !== null && mail.status === 200 ? askingNames(mail.data) : new Set();
    if (parsed?.state !== "up") {
      this.error = parsed?.detail ?? "Can't reach the launcher's page server.";
      this.#tell();
      return;
    }
    const rows = new Map<string, Past>();
    for (const past of parsed.sessions) {
      if (past.held_by || !past.session_id) continue;
      const key = pinKey(past.harness, past.session_id);
      if (!rows.has(key)) rows.set(key, past);
    }
    const wanted = [...new Set(this.#blocks.values())].filter(
      (key): key is string => key !== null && !rows.has(key));
    const outside = await Promise.all(wanted.map((key) => this.#readOne(key)));
    if (mine !== this.#asked) return;
    const gone = new Set<string>();
    for (const [index, key] of wanted.entries()) {
      const found = outside[index];
      if (found === null) gone.add(key);
      else if (found !== undefined) rows.set(key, found);
      else {
        const kept = this.rows?.get(key);
        if (kept !== undefined) rows.set(key, kept);
        if (this.gone.has(key)) gone.add(key);
      }
    }
    this.rows = rows;
    this.gone = gone;
    this.error = "";
    this.#tell();
  }

  /** By-id read of a pin outside the page. Null means absent, undefined a failed read. */
  async #readOne(key: string): Promise<Past | null | undefined> {
    const parts = parseKey(key);
    if (parts === null) return null;
    const answer = await api("launcher", `api/sessions?session=${encodeURIComponent(parts.session)}`);
    const parsed = answer.status === 200 ? parsePasts(answer.data) : null;
    if (parsed?.state !== "up") return undefined;
    return parsed.sessions.find((past) => past.harness === parts.harness) ?? null;
  }

  row(key: string): RecentRow | null {
    const past = this.rows?.get(key);
    return past === undefined ? null
      : recentRow(past, times, Date.now() / 1000, this.asking, installed("sessions"), this.#running.get(past.request_id));
  }

  all(): RecentRow[] {
    return this.rows === null ? []
      : sessionRows([...this.rows.values()], times, Date.now() / 1000, this.asking, false, this.#running);
  }
}

const shared = new Shared();

export class LauncherSessionPin extends LitElement {
  static styles = css`
    :host { display: block; min-width: 0; font-size: 13px; color: var(--moxi-text); }
    * { box-sizing: border-box; }
    .row { display: grid; grid-template-columns: max-content minmax(0, 1fr); gap: 2px 4px;
           align-items: center; }
    .row.ended .name, .row.ended .fact { color: var(--moxi-text-dim); }
    .row.ended moxi-ui-mark, .row.ended moxi-ui-harness { opacity: 0.6; }
    .name { overflow-wrap: anywhere; font-weight: 500; line-height: 18px; }
    .mark-space { width: 10px; }
    .details { grid-column: 2; display: flex; gap: 4px; align-items: center; }
    .fact { flex: 1; min-width: 0; overflow-wrap: normal; color: var(--moxi-text-dim);
            line-height: 17px; font-size: 12px; }
    moxi-ui-harness, a { flex: none; }
    a { color: var(--moxi-text); font-size: 12px; }
    @media (pointer: coarse) {
      a { display: inline-flex; align-items: center; min-height: var(--moxi-control-height); }
    }
    :focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: 1px; }
  `;

  static properties = {
    key: { type: String },
    find: { type: String },
    drawn: { state: true },
  };

  key: string | null = null;
  find: string | null = null;
  /** Bumped at each shared read, so the row draws again. */
  drawn = 0;
  #joined: string | null | undefined = undefined;
  #told = "";
  #heard = (): void => {
    this.drawn += 1;
  };

  connectedCallback(): void {
    super.connectedCallback();
    if (gateway()) return;
    this.#join();
  }

  disconnectedCallback(): void {
    super.disconnectedCallback();
    if (this.#joined !== undefined) shared.leave(this.#heard);
    this.#joined = undefined;
  }

  #join(): void {
    const key = this.key || null;
    if (this.#joined === key) return;
    if (this.#joined !== undefined) shared.leave(this.#heard);
    this.#joined = key;
    shared.join(this.#heard, key);
  }

  protected willUpdate(): void {
    if (this.isConnected && !gateway()) this.#join();
  }

  protected updated(): void {
    if (gateway() || shared.rows === null && !shared.error) return;
    if (this.key) {
      const row = shared.row(this.key);
      const detail = pinState(row, row === null && shared.gone.has(this.key));
      if (row === null && !detail.gone) return;
      this.#send("moxi-pin-state", detail);
    } else if (this.find !== null) {
      this.#send("moxi-pin-options", { items: pinOptions(shared.all(), this.find), error: shared.error });
    }
  }

  #send(type: string, detail: object): void {
    const said = `${type} ${JSON.stringify(detail)}`;
    if (said === this.#told) return;
    this.#told = said;
    this.dispatchEvent(new CustomEvent(type, { detail, bubbles: true, composed: true }));
  }

  #resume(event: MouseEvent, session: string): void {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    navigate("ui", boxRoute("resume", session));
  }

  render() {
    if (gateway() || !this.key) return nothing;
    const row = shared.row(this.key);
    if (row === null) return nothing;
    const fact = [row.time, row.words || "state not read"].filter((part) => part).join(" · ");
    return html`<div class=${row.ended ? "row ended" : "row"} data-key=${row.key} data-ended=${String(row.ended)}>
      ${row.mark ? html`<moxi-ui-mark plain state=${row.mark}></moxi-ui-mark>` : html`<span class="mark-space"></span>`}
      <span class="name" title=${row.title} data-field="name">${row.name}</span>
      <span class="details"><moxi-ui-harness size="small" name=${row.harness}></moxi-ui-harness><span class="fact"
        data-field="fact">${fact}</span>${row.resume ? html`<a href=${boxPath("resume", row.resume)} data-act="resume"
          @click=${(event: MouseEvent) => this.#resume(event, row.resume as string)}>Resume</a>` : nothing}</span>
    </div>`;
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, LauncherSessionPin);
