// <moxi-connector-page route="...">: the connector's page, drawn with the kit's
// `kitStyles` in the page's column (`.moxi-page`). It is not announced: no module places
// it, so the shell shows nothing of it.
//
// Under the shell's top line: the title `Connector`, with the Door's state line as its
// summary (`words.ts`); then the groups, in their order (`frame.ts`), each a section with
// its heading. Door and Signed in are drawn.
//
// - The reads: `/api/door` and `/api/signins`, on opening, when the tab is shown, and every
//   30 s while it is shown. A first read shows nothing for 400 ms, then `Reading…`. A read
//   that fails, or answers `error`, stands as one failure notice in its own group; the
//   other group stays.
// - The address (`frame.ts`): one thing is open at a time, and the page writes it with
//   `setAddress` whenever what is open changes. A route is opened once the reads it needs
//   are in; one the page can't read, or that names a thing it doesn't draw, opens the page
//   as it is.

import { css, html, LitElement, nothing } from "lit";
import type { TemplateResult } from "lit";
import { api, kitStyles, setAddress, WaitClock } from "/m/ui/client.js";

import {
  groupState, MODULE, parseRoute, READING, Reader, READING_AFTER_MS, REFRESH_MS, resolve, routeOf, shownGroups,
  titleOf,
} from "./frame.ts";
import type { GroupKey, GroupState, Open, OpenKind } from "./frame.ts";
import { parseSignins } from "./signins.ts";
import type { Signins } from "./signins.ts";
import { isOff, parseDoor, stateLine } from "./words.ts";
import type { Door } from "./words.ts";

const TAG = "moxi-connector-page";
export const TITLE = "Connector";

/** The groups this page draws. */
const DRAWN: readonly GroupKey[] = ["door", "signed-in"];

const STYLES = css`
  .moxi-summary strong { font-weight: 600; }
`;

export class ConnectorPage extends LitElement {
  static styles = [kitStyles, STYLES];

  static properties = {
    route: { type: String },
  };

  route = "";

  #door: Reader<Door> | null = null;
  #signins: Reader<Signins> | null = null;
  /** The route given, opened once the reads are in; null once it is. */
  #pending: Open | null = null;
  #hasPending = false;
  /** The one thing open, or null. */
  #open: Open | null = null;
  #waited = new WaitClock(READING_AFTER_MS);
  #refreshTimer: ReturnType<typeof setInterval> | undefined;

  #shown = (): void => {
    if (document.visibilityState === "visible") this.#refresh();
  };

  connectedCallback(): void {
    super.connectedCallback();
    this.#waited.start(() => this.requestUpdate());
    this.#takeRoute();
    this.#door = new Reader(() => api(MODULE, "api/door"), parseDoor, () => this.#read());
    this.#signins = new Reader(() => api(MODULE, "api/signins"), parseSignins, () => this.#read());
    this.#refresh();
    this.#refreshTimer = setInterval(() => {
      if (document.visibilityState === "visible") this.#refresh();
    }, REFRESH_MS);
    document.addEventListener("visibilitychange", this.#shown);
  }

  disconnectedCallback(): void {
    super.disconnectedCallback();
    this.#door?.close();
    this.#signins?.close();
    this.#door = null;
    this.#signins = null;
    this.#waited.stop();
    clearInterval(this.#refreshTimer);
    document.removeEventListener("visibilitychange", this.#shown);
  }

  protected willUpdate(changed: Map<PropertyKey, unknown>): void {
    if (changed.has("route") && this.isConnected && changed.get("route") !== undefined) {
      this.#takeRoute();
      this.#openPending();
    }
  }

  #refresh(): void {
    void this.#door?.refresh();
    void this.#signins?.refresh();
  }

  #takeRoute(): void {
    this.#pending = parseRoute(this.route);
    this.#hasPending = true;
  }

  /** A read came in: what is open and can no longer be drawn closes, and a route given
   * before the reads were in is opened. */
  #read(): void {
    if (!this.#openPending() && this.#open !== null && resolve(this.#open, this.#openable()) === null) {
      this.#setOpen(null);
    }
    this.requestUpdate();
  }

  // -- the address -------------------------------------------------------------------------

  /** What the page can open now, from what it has read. */
  #openable(): { kinds: ReadonlySet<OpenKind> } {
    return { kinds: new Set<OpenKind>() };
  }

  /** Opens the route given, once both reads are in. Gives whether it did. */
  #openPending(): boolean {
    if (!this.#hasPending || this.#door?.loading !== false || this.#signins?.loading !== false) return false;
    this.#hasPending = false;
    this.#setOpen(resolve(this.#pending, this.#openable()));
    this.#pending = null;
    return true;
  }

  #setOpen(open: Open | null): void {
    this.#open = open;
    try {
      setAddress(MODULE, routeOf(open));
    } catch {
      // The page isn't the one the shell shows, or is drawn outside a shell: no address to write.
    }
    this.requestUpdate();
  }

  // -- drawing -----------------------------------------------------------------------------

  render(): TemplateResult {
    const door = this.#door?.value ?? null;
    const signins = this.#signins?.value ?? null;
    const line = door === null ? null : stateLine(door);
    const neverUsed = signins !== null && signins.live.length === 0 && signins.ended.length === 0;
    const groups = shownGroups(DRAWN, {
      elsewhere: door?.elsewhere != null,
      offAlone: door !== null && isOff(door) && neverUsed && this.#signins?.error === null,
    });
    return html`<section class="moxi-page" data-part="page">
      <header class="moxi-header">
        <h1 class="moxi-title">${TITLE}</h1>
        ${line === null ? nothing : html`<p class="moxi-summary" data-line="state">${line.heavy
          ? html`<strong>${line.text}</strong>` : line.text}</p>`}
      </header>
      ${groups.map((key) => this.#group(key))}
    </section>`;
  }

  #group(key: GroupKey): TemplateResult {
    const reader = key === "door" ? this.#door : this.#signins;
    const state = reader === null ? { kind: "waiting" as const }
      : groupState<unknown>(reader, this.#waited.waitedMs());
    return html`<section class="moxi-section" data-group=${key}>
      <div class="moxi-section-head"><h2>${titleOf(key)}</h2></div>
      ${this.#body(key, state)}
    </section>`;
  }

  #body(key: GroupKey, state: GroupState<unknown>): TemplateResult | typeof nothing {
    if (state.kind === "waiting") return nothing;
    if (state.kind === "reading") return html`<p class="moxi-note" data-line="reading">${READING}</p>`;
    if (state.kind === "error") {
      return html`<moxi-ui-notice kind="failure" data-line="error" summary=${state.error}></moxi-ui-notice>`;
    }
    void key;
    return nothing;
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, ConnectorPage);
