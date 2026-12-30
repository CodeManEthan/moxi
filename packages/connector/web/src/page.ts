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
import { api, installed, kitStyles, navigate, setAddress, times, WaitClock } from "/m/ui/client.js";

import {
  groupState, MODULE, parseRoute, READING, Reader, READING_AFTER_MS, REFRESH_MS, resolve, routeOf, shownGroups,
  titleOf,
} from "./frame.ts";
import type { GroupKey, GroupState, Open, OpenKind } from "./frame.ts";
import { toggled } from "./frame.ts";
import {
  ADD_A_SIGNIN, addOffered, addWays, endedRows, foldLine, liveRows, parseSignins, SHOWN_ONCE,
} from "./signins.ts";
import type { AddStep, EndedRow, SigninRow, Signins } from "./signins.ts";
import {
  doorLines, faultViews, isOff, parseDoor, proofLine, stateLine, stateMark, TURN_ON_FIRST, turnOnSteps,
} from "./words.ts";
import type { Door, DoorLine, FaultView, Step } from "./words.ts";

const TAG = "moxi-connector-page";
export const TITLE = "Connector";

/** The groups this page draws. */
const DRAWN: readonly GroupKey[] = ["door", "signed-in"];

const OPEN = "Open";
const CLOSE = "Close";
const COPY = "Copy";
const COPIED = "Copied";
/** How long a `Copy` reads `Copied`. */
const COPIED_MS = 1500;
const SERVICES = "Services";
const SETTINGS_LINK = "Settings › connector";
const SHOW = "Show";
const HIDE = "Hide";
const NAME = "Name";
const USED = "Last used";
const ABOUT = "About";
const ENDED = "Ended";

const STYLES = css`
  .moxi-summary strong { font-weight: 600; }
  .moxi-summary moxi-ui-mark { margin-right: 6px; vertical-align: -1px; }
  :is(.moxi-summary, [data-row="door"]) moxi-ui-mark[state="waiting"] { --moxi-text-dim: var(--moxi-warn); }
  /* The kit row takes text for its name. Set the slotted mark beside that first line. */
  [data-row="door"]:has(.door-mark) { position: relative; padding-inline-start: 17px; }
  .door-mark { position: absolute; inset-block-start: 11px; inset-inline-start: 0; pointer-events: none; }
  .lines { display: grid; grid-template-columns: max-content 1fr; gap: 4px 16px; margin: 8px 0 4px; }
  .lines dt { color: var(--moxi-text-dim); }
  .lines dd { margin: 0; overflow-wrap: anywhere; }
  .dim { color: var(--moxi-text-dim); }
  .faults { display: grid; gap: 8px; margin-top: 8px; }
  .fix, .step { display: flex; gap: 8px; align-items: baseline; flex-wrap: wrap; margin: 4px 0 0; }
  .fix code, .step code { overflow-wrap: anywhere; }
  .steps { margin: 8px 0 0; padding-left: 20px; }
  .signins { --moxi-row-columns: minmax(0, 2fr) minmax(0, 3fr) minmax(0, 1.4fr); }
  .fold { margin: 8px 0 0; }
  .add { margin: 8px 0; }
  .add h3 { font-size: var(--moxi-font-size); margin: 12px 0 4px; }
  .add ol { margin: 0; padding-left: 20px; }
  .add li { margin: 4px 0; }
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
  /** Which `Copy` reads `Copied`. */
  #copied: string | null = null;
  #copyTimer: ReturnType<typeof setTimeout> | undefined;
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
    clearTimeout(this.#copyTimer);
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
    const kinds = new Set<OpenKind>();
    const door = this.#door?.value ?? null;
    if (door !== null && door.elsewhere === null && this.#door?.error === null) kinds.add("door");
    const signins = this.#signins?.value ?? null;
    if (signins !== null && this.#signins?.error === null && signins.ended.length > 0) kinds.add("signed-in");
    if (addOffered(door) && this.#door?.error === null) kinds.add("add");
    return { kinds };
  }

  /** A press on what opens `kind`: it opens, and whatever else was open closes. */
  #toggle(kind: OpenKind): void {
    this.#hasPending = false;
    this.#setOpen(resolve(toggled(this.#open, kind), this.#openable()));
  }

  #isOpen(kind: OpenKind): boolean {
    return this.#open?.kind === kind;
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
        ${line === null || door === null ? nothing : html`<p class="moxi-summary" data-line="state"><moxi-ui-mark
          plain state=${stateMark(door)}></moxi-ui-mark>${line.heavy ? html`<strong>${line.text}</strong>`
          : line.text}</p>`}
      </header>
      ${groups.map((key) => this.#group(key))}
    </section>`;
  }

  #group(key: GroupKey): TemplateResult {
    const reader = key === "door" ? this.#door : this.#signins;
    const state = reader === null ? { kind: "waiting" as const }
      : groupState<unknown>(reader, this.#waited.waitedMs());
    const add = key === "signed-in" && this.#openable().kinds.has("add");
    return html`<section class="moxi-section" data-group=${key}>
      <div class="moxi-section-head"><h2>${titleOf(key)}</h2>${add ? html`<div class="moxi-section-acts"><button
        type="button" class="moxi-button" data-action="add" aria-expanded=${this.#isOpen("add") ? "true" : "false"}
        @click=${() => this.#toggle("add")}>${ADD_A_SIGNIN}</button></div>` : nothing}</div>
      ${add && this.#isOpen("add") ? this.#add(this.#door?.value?.address ?? "") : nothing}
      ${this.#body(key, state)}
    </section>`;
  }

  #body(key: GroupKey, state: GroupState<unknown>): TemplateResult | typeof nothing {
    if (state.kind === "waiting") return nothing;
    if (state.kind === "reading") return html`<p class="moxi-note" data-line="reading">${READING}</p>`;
    if (state.kind === "error") {
      return html`<moxi-ui-notice kind="failure" data-line="error" summary=${state.error}></moxi-ui-notice>`;
    }
    if (key === "door") return this.#doorBody(state.value as Door);
    return this.#signinsBody(state.value as Signins);
  }

  // -- Signed in ---------------------------------------------------------------------------

  #signinsBody(signins: Signins): TemplateResult {
    const rows = liveRows(signins, times);
    const fold = foldLine(signins);
    const shown = this.#isOpen("signed-in");
    return html`${rows.length ? this.#table(rows.map((row) => this.#liveRow(row)), [NAME, ABOUT, USED], "live")
        : nothing}
      ${fold !== null ? html`<p class="fold dim" data-line="fold">${fold} · <button type="button" class="moxi-link"
        data-action="show-ended" aria-expanded=${shown ? "true" : "false"}
        @click=${() => this.#toggle("signed-in")}>${shown ? HIDE : SHOW}</button></p>` : nothing}
      ${fold !== null && shown ? this.#table(endedRows(signins, times).map((row) => this.#endedRow(row)),
                                             [NAME, ENDED], "ended") : nothing}`;
  }

  #table(rows: TemplateResult[], labels: string[], part: string): TemplateResult {
    return html`<div class="moxi-box"><div class="moxi-table signins" role="table" data-part=${part}
      style=${labels.length === 2 ? "--moxi-row-columns: minmax(0, 2fr) minmax(0, 4.4fr)" : ""}>
      <div class="moxi-labels" role="row">${labels.map((label) => html`<div role="columnheader">${label}</div>`)}</div>
      ${rows}
    </div></div>`;
  }

  #liveRow(row: SigninRow): TemplateResult {
    return html`<moxi-ui-row layout="table" name=${row.name} data-signin>
      <div slot="cell" role="cell" data-label=${NAME}><span class="moxi-state"><moxi-ui-mark plain
        state=${row.mark}></moxi-ui-mark></span> <span data-line="name">${row.name}</span></div>
      <div slot="cell" role="cell" data-label=${ABOUT} data-line="about">${row.phrases.join(" · ")}</div>
      <div slot="cell" role="cell" data-label=${USED} data-line="used">${row.fact}</div>
    </moxi-ui-row>`;
  }

  #endedRow(row: EndedRow): TemplateResult {
    return html`<moxi-ui-row layout="table" name=${row.name} data-ended>
      <div slot="cell" role="cell" data-label=${NAME}><span class="moxi-state"><moxi-ui-mark plain
        state="off"></moxi-ui-mark></span> <span data-line="name">${row.name}</span></div>
      <div slot="cell" role="cell" data-label=${ENDED} data-line="ended">${row.ended}</div>
    </moxi-ui-row>`;
  }

  #add(address: string): TemplateResult {
    return html`<div class="add" data-part="add">${addWays(address).map((way, w) => html`<h3>${way.title}</h3>
      <ol>${way.steps.map((step, i) => this.#addStep(step, `add:${w}:${i}`))}</ol>`)}
      <p class="dim" data-line="shown-once">${SHOWN_ONCE}</p>
    </div>`;
  }

  #addStep(step: AddStep, what: string): TemplateResult {
    return html`<li data-step=${what}>${step.before}${step.copy !== null ? html` <code>${step.copy}</code>${
      this.#copyButton(what, step.copy)}` : nothing}${step.after}</li>`;
  }

  // -- the Door ----------------------------------------------------------------------------

  #doorBody(door: Door): TemplateResult {
    const line = stateLine(door);
    if (door.elsewhere !== null) return html`<p data-line="elsewhere">${door.elsewhere}</p>`;
    const proof = proofLine(door, times);
    const open = this.#isOpen("door");
    const faults = faultViews(door);
    return html`<moxi-ui-row data-row="door" name=${line?.text ?? ""}
        lead=${proof[0] ?? nothing} lead-more=${proof[1] ?? nothing} toggles ?open=${open}
        @moxi-row-toggle=${() => this.#toggle("door")}>
        ${line === null ? nothing : html`<moxi-ui-mark slot="acts" class="door-mark"
          plain state=${stateMark(door)}></moxi-ui-mark>`}
        <button slot="acts" type="button" class="moxi-button moxi-small moxi-quiet" data-action="open-door"
          aria-expanded=${open ? "true" : "false"} @click=${() => this.#toggle("door")}>${open ? CLOSE : OPEN}</button>
        ${open ? this.#doorLines(doorLines(door, times, { services: installed("services") })) : nothing}
      </moxi-ui-row>
      ${faults.length ? html`<div class="faults" data-part="faults">${faults.map((one, i) => this.#fault(one, i))}</div>`
        : nothing}
      ${isOff(door) ? this.#steps(turnOnSteps(installed("tunnel"))) : nothing}`;
  }

  #doorLines(lines: DoorLine[]): TemplateResult {
    return html`<dl class="lines" data-part="door-lines">${lines.map((one) => html`<dt data-label=${one.key}>${
      one.label}</dt><dd data-line=${one.key}>${this.#lineValue(one)}${one.copy !== null
      ? html` ${this.#copyButton(`line:${one.key}`, one.copy)}` : nothing}${one.note !== null
      ? html` <span class="dim">${one.note}</span>` : nothing}${one.link === "services" && one.key === "server"
      ? html` <button type="button" class="moxi-link" data-action="services"
          @click=${() => navigate("services", "row/connector/server")}>${SERVICES}</button>` : nothing}</dd>`)}</dl>`;
  }

  #lineValue(one: DoorLine): TemplateResult | string {
    if (one.key === "settings") {
      return html`<button type="button" class="moxi-link" data-action="settings"
        @click=${() => navigate("ui", "settings/connector")}>${SETTINGS_LINK}</button>`;
    }
    if (one.key === "withheld") {
      return html`${one.value} <button type="button" class="moxi-link" data-action="settings"
        @click=${() => navigate("ui", "settings/connector")}>${SETTINGS_LINK}</button>`;
    }
    if (one.copy !== null) return html`<code>${one.value}</code>`;
    return one.value;
  }

  #fault(fault: FaultView, i: number): TemplateResult {
    return html`<div data-fault=${fault.kind}>
      <moxi-ui-notice kind=${fault.notice} summary=${fault.what} cause=${fault.why}></moxi-ui-notice>
      ${fault.fix !== null ? html`<p class="fix" data-line="fix"><code>${fault.fix}</code>${fault.copy
        ? this.#copyButton(`fault:${i}`, fault.fix) : nothing}</p>` : nothing}
    </div>`;
  }

  #steps(steps: Step[]): TemplateResult {
    return html`<div data-part="turn-on">
      <p class="dim" data-line="turn-on">${TURN_ON_FIRST}</p>
      <ol class="steps">${steps.map((step, i) => html`<li class="step" data-step=${i + 1}>${step.command !== null
        ? html`<code>${step.command}</code>${this.#copyButton(`step:${i}`, step.command)}` : step.text}</li>`)}</ol>
    </div>`;
  }

  // -- copying -----------------------------------------------------------------------------

  /** Puts `text` on the clipboard; the `Copy` named `what` then reads `Copied` for a while. */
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

  #copyButton(what: string, text: string): TemplateResult {
    return html`<button type="button" class="moxi-button moxi-small" data-action="copy" data-copy=${what}
      @click=${() => void this.#copy(what, text)}>${this.#copied === what ? COPIED : COPY}</button>`;
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, ConnectorPage);
