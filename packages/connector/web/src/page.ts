// <moxi-connector-page route="...">: the connector's page, drawn with the kit's
// `kitStyles` in the page's column (`.moxi-page`), announced among the shell's setup pages.
//
// Under the shell's top line: the title `Connector`, with the Door's state line as its
// summary (`words.ts`); then the groups, in their order (`frame.ts`), each a section with
// its heading: Door, Today, Signed in, Refused and Offers.
//
// - The reads: `/api/door`, `/api/calls`, `/api/signins` and `/api/refused`, and with
//   comms installed comms' `/api/roster`, on opening, when the tab is shown, and every 30 s
//   while it is shown; an earlier day's list, while it is open, with them. A first read shows nothing for 400 ms, then `Reading…`. A read
//   that fails, or answers `error`, stands as one failure notice in its own group; the
//   other group stays.
// - The address (`frame.ts`): one thing is open at a time, and the page writes it with
//   `setAddress` whenever what is open changes. A route is opened once the reads it needs
//   are in; one the page can't read, or that names a thing it doesn't draw, opens the page
//   as it is. Opening an address never presses anything.
// - The acts (`acts.ts`): `Shut off` in the Door's row opens its confirm in place (the
//   address `shut`), one line per step that will run; `Shut it off` sends it, and the
//   confirm becomes the report, a line per step as it ends. Each press is one job; the page
//   reads everything again when it ends. `Revoke` on a live sign-in's row opens its
//   confirm under the row (the address `signed-in/<id>`); `Check again` on the opened
//   Door's Checked line runs the check at once, as it only looks. What a press ended in
//   stays readable until it is closed or something else is pressed: under its row or line
//   while the page draws that, else in its group, under the Door's row or at the foot of
//   Signed in. No act is drawn on the phone.

import { css, html, LitElement, nothing } from "lit";
import type { TemplateResult } from "lit";
import { api, gateway, installed, kitStyles, navigate, setAddress, times, WaitClock } from "/m/ui/client.js";

import {
  CHECK_AGAIN, checkOutcome, KEEP_IT, LEAVE_IT_ON, MAYBE_DONE, outcomePlace, reportLines, REVOKE, revokeConfirm,
  revokeOutcome, Runner, SHUT_IT_OFF, SHUT_OFF, shutConfirm, shutOffered, TERMINAL_VERB, TO_REOPEN,
} from "./acts.ts";
import type { Act, Fix, Outcome, Press, ReportLine } from "./acts.ts";

import {
  groupState, MODULE, parseRoute, READING, Reader, READING_AFTER_MS, REFRESH_MS, resolve, routeOf, shownGroups,
  titleOf,
} from "./frame.ts";
import type { GroupKey, GroupState, Open, OpenKind } from "./frame.ts";
import { toggled } from "./frame.ts";
import {
  ADD_A_SIGNIN, addOffered, addWays, endedRows, foldLine, liveRows, parseSignins, SHOWN_ONCE,
} from "./signins.ts";
import type { AddStep, EndedRow, Signin, SigninRow, Signins } from "./signins.ts";
import {
  callRows, closedLine, dayMark, dayWords, EARLIER_DAYS, parseCalls, TODAY_FOOT,
} from "./today.ts";
import type { CallRow, Calls } from "./today.ts";
import {
  closedLine as refusedLine, holdsAny, parseRefused, REFUSED_FOOT, refusedLines,
} from "./refused.ts";
import type { Refused, RefusedLine } from "./refused.ts";
import {
  byModule, closedLine as offersLine, identities, offered, onComms, OWN_NAME, parseRoster, ROSTER_UNREADABLE,
} from "./offers.ts";
import type { Roster } from "./offers.ts";
import {
  APPS_URL, doorLines, faultViews, isOff, parseDoor, proofLine, SECURITY_NOTES, SECURITY_URL, stateLine, stateMark,
  TURN_ON_FIRST, turnOnSteps, WHERE_EACH_APP,
} from "./words.ts";
import type { Door, DoorLine, FaultView, Step } from "./words.ts";

const TAG = "moxi-connector-page";
export const TITLE = "Connector";

/** The groups this page draws. */
const DRAWN: readonly GroupKey[] = ["door", "today", "signed-in", "refused", "offers"];
/** Comms' module, whose roster names the connector's own names. */
const COMMS = "comms";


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
const TIME = "Time";
const DID = "What it did";
const AT_YOUR_TERMINAL = "At your terminal:";

const STYLES = css`
  .moxi-summary strong { font-weight: 600; }
  .moxi-summary moxi-ui-mark { margin-right: 6px; vertical-align: -1px; }
  :is(.moxi-summary, [data-row]) moxi-ui-mark[state="waiting"] { --moxi-text-dim: var(--moxi-warn); }
  /* The kit row takes text for its name. Set the slotted mark beside that first line. */
  [data-row]:has(.door-mark) { position: relative; padding-inline-start: 17px; }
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
  .calls { --moxi-row-columns: minmax(0, 0.8fr) minmax(0, 1.6fr) minmax(0, 4fr); }
  .foot { margin: 8px 0 0; }
  .days { display: flex; flex-wrap: wrap; gap: 4px 12px; align-items: baseline; margin: 4px 0 0; }
  .days [aria-current="true"] { font-weight: 600; }
  .refused { margin: 8px 0 0; padding: 0; list-style: none; display: grid; gap: 4px; }
  .refused li { overflow-wrap: anywhere; }
  .offers h3 { font-size: var(--moxi-font-size); margin: 12px 0 4px; }
  .offers ul { margin: 0; padding: 0; list-style: none; display: grid; gap: 2px; }
  .offers li { overflow-wrap: anywhere; }
  [data-cell="did"] moxi-ui-mark[state="waiting"] { --moxi-text-dim: var(--moxi-warn); }
  /* The acts: the confirm and the report in place, under the row they belong to. The
     button that closes takes the warning colour. */
  .moxi-button.warn { border-color: var(--moxi-danger); color: var(--moxi-danger); }
  .act { margin: 8px 0 4px; padding: 8px 0 8px 12px; border-left: 2px solid var(--moxi-border-strong); }
  .act .q { font-weight: 600; margin: 0 0 4px; }
  .act ul { margin: 4px 0; padding-left: 20px; }
  .act li { margin: 2px 0; overflow-wrap: anywhere; }
  .act p { margin: 4px 0; overflow-wrap: anywhere; }
  .act .buttons { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 8px; }
  .report { margin: 4px 0; padding: 0; list-style: none; display: grid; gap: 4px; }
  .report li { overflow-wrap: anywhere; }
  .report li[data-state="running"] { color: var(--moxi-text-dim); }
  .report li[data-state="failed"] > .said { font-weight: 600; }
  .report moxi-ui-mark { margin-right: 6px; vertical-align: -1px; }
  .report moxi-ui-mark[state="failed"] { --moxi-text-dim: var(--moxi-danger); }
  .heavy { font-weight: 600; }
  [data-line="checked"] .act { margin: 4px 0 0; }
`;

export class ConnectorPage extends LitElement {
  static styles = [kitStyles, STYLES];

  static properties = {
    route: { type: String },
  };

  route = "";

  #door: Reader<Door> | null = null;
  #signins: Reader<Signins> | null = null;
  #calls: Reader<Calls> | null = null;
  #refused: Reader<Refused> | null = null;
  #roster: Reader<Roster> | null = null;
  /** The list of the earlier day open in Today or Refused, with its day. */
  #day: { kind: "today" | "refused"; day: string; reader: Reader<Calls> | Reader<Refused> } | null = null;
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
  #acts: Runner | null = null;
  /** The name of the sign-in Revoke was last pressed on, for its outcome once the row left. */
  #revoking: string | null = null;

  #shown = (): void => {
    if (document.visibilityState === "visible") this.#refresh();
  };

  connectedCallback(): void {
    super.connectedCallback();
    this.#waited.start(() => this.requestUpdate());
    this.#takeRoute();
    this.#acts = new Runner({
      send: (path, body) => api(MODULE, path, body),
      random: () => crypto.getRandomValues(new Uint8Array(16)),
      now: () => Date.now() / 1000,
      later: (fn, ms) => setTimeout(fn, ms),
      cancel: (timer) => clearTimeout(timer as ReturnType<typeof setTimeout>),
      changed: () => this.requestUpdate(),
      settled: () => this.#refresh(),
    });
    this.#door = new Reader(() => api(MODULE, "api/door"), parseDoor, () => this.#read());
    this.#signins = new Reader(() => api(MODULE, "api/signins"), parseSignins, () => this.#read());
    this.#calls = new Reader(() => api(MODULE, "api/calls"), parseCalls, () => this.#read());
    this.#refused = new Reader(() => api(MODULE, "api/refused"), parseRefused, () => this.#read());
    if (installed(COMMS)) this.#roster = new Reader(() => api(COMMS, "api/roster"), parseRoster, () => this.#read());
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
    this.#calls?.close();
    this.#refused?.close();
    this.#roster?.close();
    this.#day?.reader.close();
    this.#acts?.close();
    this.#acts = null;
    this.#door = null;
    this.#signins = null;
    this.#calls = null;
    this.#refused = null;
    this.#roster = null;
    this.#day = null;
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
    void this.#calls?.refresh();
    void this.#refused?.refresh();
    void this.#roster?.refresh();
    void this.#day?.reader.refresh();
  }

  #takeRoute(): void {
    this.#pending = parseRoute(this.route);
    this.#hasPending = true;
  }

  /** A read came in: what is open and can no longer be drawn closes, and a route given
   * before the reads were in is opened. */
  #read(): void {
    if (!this.#openPending() && this.#open !== null && this.#resolve(this.#open) === null) {
      this.#setOpen(null);
    }
    this.requestUpdate();
  }

  // -- the address -------------------------------------------------------------------------

  /** What the page can open now, from what it has read, with the kept days of `kind`. */
  #openable(kind: OpenKind | null = null): { kinds: ReadonlySet<OpenKind>; days?: readonly string[];
                                            grants?: readonly string[] } {
    const kinds = new Set<OpenKind>();
    const door = this.#door?.value ?? null;
    if (door !== null && door.elsewhere === null && this.#door?.error === null) kinds.add("door");
    if (this.#acting() && shutOffered(door) && this.#door?.error === null && !this.#acts?.busy("shut-off")) {
      kinds.add("shut");
    }
    const signins = this.#signins?.value ?? null;
    if (signins !== null && this.#signins?.error === null && signins.ended.length > 0) kinds.add("signed-in");
    const grants = signins !== null && this.#signins?.error === null ? signins.live.map((row) => row.id) : [];
    if (this.#acting() && grants.length > 0) kinds.add("revoke");
    if (addOffered(door) && this.#door?.error === null) kinds.add("add");
    const calls = this.#calls?.value ?? null;
    if (calls !== null && this.#calls?.error === null && (calls.calls.length > 0 || calls.earlier.length > 0)) {
      kinds.add("today");
    }
    const refused = this.#refused?.value ?? null;
    if (refused !== null && this.#refused?.error === null && (holdsAny(refused) || refused.earlier.length > 0)) {
      kinds.add("refused");
    }
    if (offered(door) && this.#door?.error === null) kinds.add("offers");
    const days = kind === "today" ? calls?.earlier : kind === "refused" ? refused?.earlier : [];
    return { kinds, days: days ?? [], grants };
  }

  #resolve(open: Open | null): Open | null {
    return resolve(open, this.#openable(open?.kind ?? null));
  }

  /** A press on what opens `kind`: it opens, and whatever else was open closes. */
  #toggle(kind: OpenKind, day: string | null = null, grant: string | null = null): void {
    this.#hasPending = false;
    this.#setOpen(this.#resolve(toggled(this.#open, kind, day, grant)));
  }

  #isOpen(kind: OpenKind): boolean {
    return this.#open?.kind === kind;
  }

  /** Opens the route given, once both reads are in. Gives whether it did. */
  #openPending(): boolean {
    if (!this.#hasPending || this.#door?.loading !== false || this.#signins?.loading !== false
        || this.#calls?.loading !== false || this.#refused?.loading !== false) return false;
    this.#hasPending = false;
    this.#setOpen(this.#resolve(this.#pending));
    this.#pending = null;
    return true;
  }

  #setOpen(open: Open | null): void {
    this.#open = open;
    this.#takeDay(open);
    try {
      setAddress(MODULE, routeOf(open));
    } catch {
      // The page isn't the one the shell shows, or is drawn outside a shell: no address to write.
    }
    this.requestUpdate();
  }

  /** Reads the list of the earlier day open in Today or Refused, and stops reading one no
   * longer open. */
  #takeDay(open: Open | null): void {
    const kind = open?.kind === "today" || open?.kind === "refused" ? open.kind : null;
    const day = kind === null ? null : open?.day ?? null;
    if (this.#day?.kind === kind && this.#day?.day === day) return;
    this.#day?.reader.close();
    this.#day = null;
    if (kind === null || day === null) return;
    const path = `api/${kind === "today" ? "calls" : "refused"}?day=${encodeURIComponent(day)}`;
    const reader = kind === "today"
      ? new Reader(() => api(MODULE, path), parseCalls, () => this.requestUpdate())
      : new Reader(() => api(MODULE, path), parseRefused, () => this.requestUpdate());
    this.#day = { kind, day, reader };
    void reader.refresh();
  }

  // -- the acts ----------------------------------------------------------------------------

  /** Whether this page draws acts: not on the phone. */
  #acting(): boolean {
    try {
      return !gateway();
    } catch {
      return true;
    }
  }

  #press(act: Act, body: Record<string, unknown> = {}): void {
    if (this.#acts?.press(act, body) == null) return;
    if (act === "shut-off" || act === "revoke") {
      this.#hasPending = false;
      this.#setOpen(null);
    }
  }

  #dismiss(act: Act): void {
    this.#acts?.clear(act);
    this.requestUpdate();
  }

  /** A press's refusal, or that it may have been done, with the verb that does the same at
   * the terminal. Null while it runs or once it ended. */
  #pressNotice(press: Press): TemplateResult | typeof nothing {
    if (press.state === "maybe") return html`<p class="said" data-line="maybe">${MAYBE_DONE}</p>`;
    if (press.state !== "refused") return nothing;
    const verb = TERMINAL_VERB[press.act];
    return html`<moxi-ui-notice kind="failure" data-line="refused" summary=${press.refusal ?? ""}></moxi-ui-notice>
      <p class="fix" data-line="verb">${AT_YOUR_TERMINAL} <code>${verb}</code>${this.#copyButton(`verb:${press.act}`,
        verb)}</p>`;
  }

  #fixes(fixes: readonly Fix[], what: string): TemplateResult | typeof nothing {
    if (fixes.length === 0) return nothing;
    return html`${fixes.map((one, i) => html`<p class="fix" data-line="fix">${one.command !== null ? html`<code>${
      one.command}</code>${this.#copyButton(`${what}:${i}`, one.command)}` : nothing}${one.note !== null
      ? html`<span class="dim">${one.note}</span>` : nothing}</p>`)}`;
  }

  /** A press's outcome under its row or line: running dim, a failure heavy with its fixes,
   * then a refusal or that it may have been done. Drawn apart from its row, `about` first
   * names what it was about. */
  #outcome(press: Press, outcome: Outcome | null, part: string, about: string | null = null): TemplateResult {
    return html`<div class="act" data-part=${part} data-state=${press.state}>${about !== null ? html`<p class="dim"
      data-line="about">${about}</p>` : nothing}${outcome !== null ? html`<p
      data-line="outcome" data-state=${outcome.state} class=${outcome.state === "running" ? "dim"
      : outcome.state === "failed" ? "said heavy" : "said"}>${outcome.text}</p>${this.#fixes(outcome.fixes,
      `${part}:fix`)}` : nothing}${this.#pressNotice(press)}${press.state !== "sending" && press.state !== "running"
      ? html`<div class="buttons"><button type="button" class="moxi-button moxi-small" data-action="close-${part}"
        @click=${() => this.#dismiss(press.act)}>${CLOSE}</button></div>` : nothing}</div>`;
  }

  /** `Check again` on the Checked line, and its outcome under it. */
  #checkAgain(): TemplateResult | typeof nothing {
    if (!this.#acting()) return nothing;
    return html` <button type="button" class="moxi-button moxi-small" data-action="check-again"
      ?disabled=${this.#acts?.busy("check") ?? false} @click=${() => this.#press("check")}>${CHECK_AGAIN}</button>
      ${this.#checkOutcome("here")}`;
  }

  /** Whether the opened Door draws its Checked line, where Check again's outcome goes. */
  #checkedDrawn(): boolean {
    const door = this.#door?.error === null ? this.#door.value : null;
    return door !== null && door.elsewhere === null && this.#isOpen("door")
      && doorLines(door, times, { services: installed("services") }).some((one) => one.key === "checked");
  }

  /** Check again's outcome, if it is drawn at `place`. */
  #checkOutcome(place: "here" | "apart"): TemplateResult | typeof nothing {
    const press = this.#acts?.presses.get("check");
    if (press === undefined) return nothing;
    const outcome = checkOutcome(press);
    if (outcomePlace(press, outcome, this.#checkedDrawn()) !== place) return nothing;
    return this.#outcome(press, outcome, "check-outcome");
  }

  /** The live rows the page draws, by id. */
  #liveIds(): ReadonlySet<string> {
    const signins = this.#signins?.error === null ? this.#signins.value : null;
    return new Set(signins === null ? [] : liveRows(signins, times).map((row) => row.id));
  }

  /** Revoke's outcome, if it is drawn at `place`: under the row of `grant`, or apart. */
  #revokeOutcome(place: "here" | "apart", grant: string | null = null): TemplateResult | typeof nothing {
    const press = this.#acts?.presses.get("revoke");
    if (press === undefined || (place === "here" && press.grant !== grant)) return nothing;
    const outcome = revokeOutcome(press, this.#revoking ?? "");
    const drawn = press.grant !== null && this.#liveIds().has(press.grant);
    if (outcomePlace(press, outcome, drawn) !== place) return nothing;
    return this.#outcome(press, outcome, "revoke-outcome", place === "apart" ? this.#revoking : null);
  }

  /** Revoke's confirm, under its row. */
  #revokeConfirm(row: Signin, name: string): TemplateResult {
    const confirm = revokeConfirm(row, times);
    return html`<div class="act" data-part="revoke-confirm">
      <p class="q" data-line="question">${confirm.question}</p>
      ${confirm.lines.map((one) => html`<p class="dim" data-line="will">${one}</p>`)}
      <div class="buttons">
        <button type="button" class="moxi-button warn" data-action="revoke-it"
          @click=${() => {
            if (!this.#acts?.busy("revoke")) this.#revoking = name;
            this.#press("revoke", { grant: row.id });
          }}>${REVOKE}</button>
        <button type="button" class="moxi-button" data-action="keep-it"
          @click=${() => this.#toggle("revoke", null, row.id)}>${KEEP_IT}</button>
      </div>
    </div>`;
  }

  /** Shut off's confirm, in place under the Door's row. */
  #shutConfirm(door: Door): TemplateResult {
    const confirm = shutConfirm(door, this.#signins?.error === null ? this.#signins.value : null, times,
                                { tunnel: installed("tunnel"), comms: installed(COMMS) });
    return html`<div class="act" data-part="shut-confirm">
      <ul data-part="shut-lines">${confirm.lines.map((one) => html`<li data-line="will">${one}</li>`)}</ul>
      <p class="dim" data-line="reopen">${TO_REOPEN}</p>
      <ol class="steps">${confirm.reopen.map((step, i) => html`<li class="step" data-step=${i + 1}>${step.command
        !== null ? html`<code>${step.command}</code>${this.#copyButton(`reopen:${i}`, step.command)}`
        : step.text}</li>`)}</ol>
      ${confirm.after.map((one) => html`<p class="dim" data-line="after">${one}</p>`)}
      <div class="buttons">
        <button type="button" class="moxi-button warn" data-action="shut-it-off"
          @click=${() => this.#press("shut-off")}>${SHUT_IT_OFF}</button>
        <button type="button" class="moxi-button" data-action="leave-it-on"
          @click=${() => this.#toggle("shut")}>${LEAVE_IT_ON}</button>
      </div>
    </div>`;
  }

  /** Shut off's report: a line per step that has started, then whether it may have been
   * done; `Close` once it is over. */
  #shutReport(press: Press): TemplateResult {
    const lines = reportLines(press, Date.now() / 1000, { tunnel: installed("tunnel") });
    const over = press.state !== "sending" && press.state !== "running";
    return html`<div class="act" data-part="shut-report" data-state=${press.state}>
      ${lines.length ? html`<ul class="report">${lines.map((one) => this.#reportLine(one))}</ul>` : nothing}
      ${this.#pressNotice(press)}
      ${over ? html`<div class="buttons"><button type="button" class="moxi-button moxi-small" data-action="close-report"
        @click=${() => this.#dismiss("shut-off")}>${CLOSE}</button></div>` : nothing}
    </div>`;
  }

  #reportLine(one: ReportLine): TemplateResult {
    const mark = one.state === "failed" ? "failed" : one.state === "running" ? "running" : "done";
    return html`<li data-step=${one.step} data-state=${one.state}><moxi-ui-mark plain state=${mark}></moxi-ui-mark
      ><span class="said" data-line="said">${one.text}</span>${one.at !== null ? html` <span class="dim"
      data-line="at">${times.clock(one.at)}</span>` : nothing}${one.note !== null ? html`<p class="dim"
      data-line="held">${one.note}</p>` : nothing}${this.#fixes(one.fixes, `fix:${one.step}`)}</li>`;
  }

  // -- drawing -----------------------------------------------------------------------------

  render(): TemplateResult {
    const door = this.#door?.value ?? null;
    const signins = this.#signins?.value ?? null;
    const line = door === null ? null : stateLine(door);
    const neverUsed = signins !== null && signins.live.length === 0 && signins.ended.length === 0;
    const groups = shownGroups(DRAWN.filter((key) => this.#has(key)), {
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
      ${groups.map((key) => this.#group(key, !groups.includes("signed-in")))}
    </section>`;
  }

  #reader(key: GroupKey): Reader<{ state: string; detail: string | null }> | null {
    if (key === "door") return this.#door;
    if (key === "today") return this.#calls;
    if (key === "refused") return this.#refused;
    if (key === "offers") return this.#door;
    return this.#signins;
  }

  /** Whether a group has anything to draw: Today only with a call today or on an earlier
   * day, or a read that failed. */
  #has(key: GroupKey): boolean {
    if (key === "today") {
      const read = this.#calls;
      if (read === null || read.error !== null) return read !== null;
      return read.value !== null && (read.value.calls.length > 0 || read.value.earlier.length > 0);
    }
    if (key === "refused") {
      const read = this.#refused;
      if (read === null || read.error !== null) return read !== null;
      return read.value !== null && (holdsAny(read.value) || read.value.earlier.length > 0);
    }
    if (key === "offers") return this.#door?.error === null && offered(this.#door.value);
    return true;
  }

  /** A group with its heading. `revokeHere`: Signed in isn't shown, so the Door's group
   * holds Revoke's outcome once its row left. */
  #group(key: GroupKey, revokeHere = false): TemplateResult {
    const reader = this.#reader(key);
    const state = reader === null ? { kind: "waiting" as const }
      : groupState<unknown>(reader, this.#waited.waitedMs());
    const add = key === "signed-in" && this.#openable().kinds.has("add");
    return html`<section class="moxi-section" data-group=${key}>
      <div class="moxi-section-head"><h2>${titleOf(key)}</h2>${add ? html`<div class="moxi-section-acts"><button
        type="button" class="moxi-button" data-action="add" aria-expanded=${this.#isOpen("add") ? "true" : "false"}
        @click=${() => this.#toggle("add")}>${ADD_A_SIGNIN}</button></div>` : nothing}</div>
      ${add && this.#isOpen("add") ? this.#add(this.#door?.value?.address ?? "") : nothing}
      ${this.#body(key, state)}
      ${key === "door" ? this.#checkOutcome("apart") : nothing}
      ${key === "signed-in" || (key === "door" && revokeHere) ? this.#revokeOutcome("apart") : nothing}
    </section>`;
  }

  #body(key: GroupKey, state: GroupState<unknown>): TemplateResult | typeof nothing {
    return this.#stated(state, (value) => {
      if (key === "door") return this.#doorBody(value as Door);
      if (key === "today") return this.#todayBody(value as Calls);
      if (key === "refused") return this.#refusedBody(value as Refused);
      if (key === "offers") return this.#offersBody(value as Door);
      return this.#signinsBody(value as Signins);
    });
  }

  /** A read's state drawn: nothing yet, `Reading…`, its error as a failure notice, or its value. */
  #stated(state: GroupState<unknown>, draw: (value: unknown) => TemplateResult | typeof nothing)
    : TemplateResult | typeof nothing {
    if (state.kind === "waiting") return nothing;
    if (state.kind === "reading") return html`<p class="moxi-note" data-line="reading">${READING}</p>`;
    if (state.kind === "error") {
      return html`<moxi-ui-notice kind="failure" data-line="error" summary=${state.error}></moxi-ui-notice>`;
    }
    return draw(state.value);
  }

  // -- Today -------------------------------------------------------------------------------

  #todayBody(calls: Calls): TemplateResult {
    const open = this.#isOpen("today");
    const day = open ? this.#open?.day ?? null : null;
    const line = closedLine(calls, times);
    return html`<moxi-ui-row data-row="today" name=${line} toggles ?open=${open}
        @moxi-row-toggle=${() => this.#toggle("today")}>
        <moxi-ui-mark slot="acts" class="door-mark" plain state=${dayMark(calls)}></moxi-ui-mark>
        <button slot="acts" type="button" class="moxi-button moxi-small moxi-quiet" data-action="open-today"
          aria-expanded=${open ? "true" : "false"} @click=${() => this.#toggle("today")}>${open ? CLOSE : OPEN}</button>
      </moxi-ui-row>
      ${open ? html`${day === null ? this.#callTable(calls) : this.#dayList("today", day)}
        <p class="foot dim" data-line="today-foot">${TODAY_FOOT}</p>
        ${this.#earlier(calls.earlier, "today", day)}` : nothing}`;
  }

  /** An earlier day's list, from its own read. */
  #dayList(kind: "today" | "refused", day: string): TemplateResult {
    const reader = this.#day?.kind === kind && this.#day.day === day ? this.#day.reader : null;
    const state = reader === null ? { kind: "waiting" as const }
      : groupState<unknown>(reader, this.#waited.waitedMs());
    return html`<p class="dim" data-line="day">${dayWords(day, times)}</p>${this.#stated(state,
      (value) => (kind === "today" ? this.#callTable(value as Calls) : this.#refusedList(value as Refused)))}`;
  }

  // -- Offers ------------------------------------------------------------------------------

  #offersBody(door: Door): TemplateResult {
    const open = this.#isOpen("offers");
    return html`<moxi-ui-row data-row="offers" name=${offersLine(door)} toggles ?open=${open}
        @moxi-row-toggle=${() => this.#toggle("offers")}>
        <moxi-ui-mark slot="acts" class="door-mark" plain state="idle"></moxi-ui-mark>
        <button slot="acts" type="button" class="moxi-button moxi-small moxi-quiet" data-action="open-offers"
          aria-expanded=${open ? "true" : "false"} @click=${() => this.#toggle("offers")}>${open ? CLOSE
          : OPEN}</button>
      </moxi-ui-row>
      ${open ? html`<div class="offers" data-part="offers">${byModule(door.tools ?? []).map((group) => html`
        <h3 data-module=${group.module}>${group.module}</h3>
        <ul>${group.tools.map((tool) => html`<li data-tool=${tool.name}>${tool.title === null
          ? html`<span data-line="tool">${tool.name}</span>` : html`<span data-line="tool">${tool.title}</span>
          <span class="dim" data-line="name">${tool.name}</span>`}</li>`)}</ul>`)}
        ${this.#roster !== null ? this.#comms() : nothing}</div>` : nothing}`;
  }

  /** With comms installed: the name the connector sends under, and each name of its own
   * that comms' roster lists, opening that agent on comms' page. */
  #comms(): TemplateResult {
    const day = this.#day?.kind === "today" ? (this.#day.reader as Reader<Calls>).value : null;
    const names = identities(this.#signins?.value ?? null, [this.#calls?.value ?? null, day]);
    const roster = this.#roster?.error === null ? this.#roster.value : null;
    const links = roster === null ? [] : onComms(names, roster.names);
    return html`<p class="dim" data-line="own-name">${OWN_NAME}</p>
      ${this.#roster?.error != null ? html`<p class="dim" data-line="roster">${ROSTER_UNREADABLE}</p>` : nothing}
      ${links.length ? html`<p class="days" data-part="on-comms">${links.map((one) => html`<button type="button"
        class="moxi-link" data-agent=${one.name} @click=${() => navigate(COMMS, one.route)}>${one.text}</button>`)}</p>`
        : nothing}`;
  }

  // -- Refused -----------------------------------------------------------------------------

  #refusedBody(refused: Refused): TemplateResult {
    const open = this.#isOpen("refused");
    const day = open ? this.#open?.day ?? null : null;
    return html`<moxi-ui-row data-row="refused" name=${refusedLine(refused)} toggles ?open=${open}
        @moxi-row-toggle=${() => this.#toggle("refused")}>
        <moxi-ui-mark slot="acts" class="door-mark" plain state="idle"></moxi-ui-mark>
        <button slot="acts" type="button" class="moxi-button moxi-small moxi-quiet" data-action="open-refused"
          aria-expanded=${open ? "true" : "false"} @click=${() => this.#toggle("refused")}>${open ? CLOSE
          : OPEN}</button>
      </moxi-ui-row>
      ${open ? html`${day === null ? this.#refusedList(refused) : this.#dayList("refused", day)}
        <p class="foot dim" data-line="refused-foot">${REFUSED_FOOT}</p>
        ${this.#earlier(refused.earlier, "refused", day)}
        <p class="foot" data-line="refused-security">${this.#securityNotes()}</p>` : nothing}`;
  }

  #refusedList(refused: Refused): TemplateResult | typeof nothing {
    const lines = refusedLines(refused, times);
    if (lines.length === 0) return nothing;
    return html`<ul class="refused" data-part="refused">${lines.map((one) => this.#refusedLine(one))}</ul>`;
  }

  #refusedLine(one: RefusedLine): TemplateResult {
    return html`<li data-refused=${one.key}><span data-line="text">${one.text}</span>${one.note !== null
      ? html`${one.joint}<span class="dim" data-line="note">${one.note}</span>` : nothing}</li>`;
  }

  #callTable(calls: Calls): TemplateResult | typeof nothing {
    const rows = callRows(calls, times);
    if (rows.length === 0) return nothing;
    return html`<div class="moxi-box"><div class="moxi-table calls" role="table" data-part="calls">
      <div class="moxi-labels" role="row">${[TIME, NAME, DID].map((label) => html`<div
        role="columnheader">${label}</div>`)}</div>
      ${rows.map((row) => this.#callRow(row))}
    </div></div>`;
  }

  #callRow(row: CallRow): TemplateResult {
    return html`<moxi-ui-row layout="table" name=${row.name} data-call>
      <div slot="cell" role="cell" data-label=${TIME} data-line="time">${row.time}</div>
      <div slot="cell" role="cell" data-label=${NAME} data-line="name">${row.name}</div>
      <div slot="cell" role="cell" data-label=${DID} data-cell="did"><span class="moxi-state"><moxi-ui-mark plain
        state=${row.mark}></moxi-ui-mark></span> <span data-line="did">${row.did}</span>${row.ended !== null
        ? html` · <span data-line="ended">${row.ended}</span>` : nothing}${row.as !== null
        ? html` <span class="dim" data-line="as">${row.as}</span>` : nothing}</div>
    </moxi-ui-row>`;
  }

  /** `Earlier days`, each a day `earlier` lists; the one open is marked. */
  #earlier(list: readonly string[], kind: "today" | "refused", open: string | null): TemplateResult | typeof nothing {
    if (list.length === 0) return nothing;
    return html`<p class="days" data-part="${kind}-days"><span class="dim">${EARLIER_DAYS}</span>${list.map((day) => html`
      <button type="button" class="moxi-link" data-day=${day} aria-current=${open === day ? "true" : "false"}
        @click=${() => this.#toggle(kind, day)}>${dayWords(day, times)}</button>`)}</p>`;
  }

  // -- Signed in ---------------------------------------------------------------------------

  #signinsBody(signins: Signins): TemplateResult {
    const rows = liveRows(signins, times);
    const fold = foldLine(signins);
    const shown = this.#isOpen("signed-in");
    const byId = new Map(signins.live.map((one) => [one.id, one]));
    return html`${rows.length ? this.#table(rows.map((row) => this.#liveRow(row, byId.get(row.id))), [NAME, ABOUT,
                                                                                               USED], "live")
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

  #liveRow(row: SigninRow, signin: Signin | undefined): TemplateResult {
    const confirm = signin !== undefined && this.#open?.kind === "revoke" && this.#open.grant === row.id;
    const outcome = this.#revokeOutcome("here", row.id);
    const acts = this.#acting() && signin !== undefined;
    return html`<moxi-ui-row layout="table" name=${row.name} data-signin=${row.id} ?open=${confirm || outcome !== nothing}>
      <div slot="cell" role="cell" data-label=${NAME}><span class="moxi-state"><moxi-ui-mark plain
        state=${row.mark}></moxi-ui-mark></span> <span data-line="name">${row.name}</span></div>
      <div slot="cell" role="cell" data-label=${ABOUT} data-line="about">${row.phrases.join(" · ")}</div>
      <div slot="cell" role="cell" data-label=${USED}><span data-line="used">${row.fact}</span>${acts ? html` <button
        type="button" class="moxi-button moxi-small warn" data-action="revoke" aria-expanded=${confirm ? "true"
        : "false"} ?disabled=${this.#acts?.busy("revoke") ?? false}
        @click=${() => this.#toggle("revoke", null, row.id)}>${REVOKE}</button>` : nothing}</div>
      ${confirm && signin !== undefined ? this.#revokeConfirm(signin, row.name) : nothing}
      ${outcome}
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
      this.#copyButton(what, step.copy)}` : nothing}${step.after}${what === "add:0:0" ? html` <a class="moxi-link"
      href=${APPS_URL} target="_blank" rel="noopener noreferrer" data-action="apps">${WHERE_EACH_APP}</a>`
      : nothing}</li>`;
  }

  // -- the Door ----------------------------------------------------------------------------

  #doorBody(door: Door): TemplateResult {
    const line = stateLine(door);
    if (door.elsewhere !== null) return html`<p data-line="elsewhere">${door.elsewhere}</p>`;
    const proof = proofLine(door, times);
    const open = this.#isOpen("door");
    const shut = this.#isOpen("shut");
    const report = this.#acts?.presses.get("shut-off");
    const faults = faultViews(door);
    return html`<moxi-ui-row data-row="door" name=${line?.text ?? ""}
        lead=${proof[0] ?? nothing} lead-more=${proof[1] ?? nothing} toggles ?open=${open}
        @moxi-row-toggle=${() => this.#toggle("door")}>
        ${line === null ? nothing : html`<moxi-ui-mark slot="acts" class="door-mark"
          plain state=${stateMark(door)}></moxi-ui-mark>`}
        <button slot="acts" type="button" class="moxi-button moxi-small moxi-quiet" data-action="open-door"
          aria-expanded=${open ? "true" : "false"} @click=${() => this.#toggle("door")}>${open ? CLOSE : OPEN}</button>
        ${shut || this.#openable().kinds.has("shut") ? html`<button slot="acts" type="button"
          class="moxi-button moxi-small warn" data-action="shut-off" aria-expanded=${shut ? "true" : "false"}
          @click=${() => this.#toggle("shut")}>${SHUT_OFF}</button>` : nothing}
        ${open ? this.#doorLines(doorLines(door, times, { services: installed("services") })) : nothing}
      </moxi-ui-row>
      ${shut ? this.#shutConfirm(door) : nothing}
      ${report !== undefined ? this.#shutReport(report) : nothing}
      ${faults.length ? html`<div class="faults" data-part="faults">${faults.map((one, i) => this.#fault(one, i))}</div>`
        : nothing}
      ${isOff(door) ? this.#steps(turnOnSteps(installed("tunnel"))) : nothing}`;
  }

  #doorLines(lines: DoorLine[]): TemplateResult {
    return html`<dl class="lines" data-part="door-lines">${lines.map((one) => html`<dt data-label=${one.key}>${
      one.label}</dt><dd data-line=${one.key}>${this.#lineValue(one)}${one.copy !== null
      ? html` ${this.#copyButton(`line:${one.key}`, one.copy)}` : nothing}${one.note !== null
      ? html` <span class="dim">${one.note}</span>` : nothing}${one.key === "checked" ? this.#checkAgain()
      : nothing}${one.link === "services" && one.key === "server"
      ? html` <button type="button" class="moxi-link" data-action="services"
          @click=${() => navigate("services", "row/connector/server")}>${SERVICES}</button>` : nothing}</dd>`)}</dl>`;
  }

  #lineValue(one: DoorLine): TemplateResult | string {
    if (one.key === "settings") {
      return html`${this.#securityNotes()} · <button type="button" class="moxi-link" data-action="settings"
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

  /** `Security notes`: the connector's security notes, in a tab of their own. */
  #securityNotes(): TemplateResult {
    return html`<a class="moxi-link" href=${SECURITY_URL} target="_blank" rel="noopener noreferrer"
      data-action="security-notes">${SECURITY_NOTES}</a>`;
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
