// <moxi-launcher-running>: Home's Sessions row. It says in one line how many launched
// sessions run now, and reports that line to Home with a `moxi-home-row` event, with an
// item per uncovered session and a count per harness; with nothing running it reports
// null and Home shows no row. Home sets the attribute `open` to
// show it in place: then it lists the first four sessions in the row's order, each as a
// `<moxi-ui-row>` with `Open`, led by ui's `<moxi-ui-harness>` mark of its harness, and
// `All sessions (N)` under them.
//
// Home sets the property `facts`, other modules' facts about sessions by each session's
// claim: a typed name takes the place of the launcher's, and a session in a turn or idle
// gets ui's `<moxi-ui-mark>` beside its harness mark, with the state's word leading its
// second line. While Home sets the attribute `needs-drawn`, Home draws the uncovered
// sessions itself, so the row leaves them out of its line and its list.
//
// It reads `/api/running` each time it is connected and each time the document is shown
// again. At the desk it follows the topic `running`; on the phone, which has no stream, it
// reads the route again every `POLL_MS` while the document is shown. On the phone it holds
// itself open and its rows carry no time, no message and no act.
//
// `Open` goes to the session's transcript on sessions' page, and `All sessions` to that
// page's list. Without sessions installed, `Open` goes to the launch's row in Home's
// Launches list, opened, and `All sessions` to turns' Live sessions, or with turns not
// installed either to Home's Launches list, which the phone doesn't show: there the row
// has no `All sessions`. The row's words are worked out in `running-model.ts`.

import { css, html, LitElement, nothing } from "lit";
import type { PropertyValues } from "lit";
import { repeat } from "lit/directives/repeat.js";
import { api, gateway, installed, navigate, setAddress, subscribe, times } from "/m/ui/client.js";

import { go } from "./go.ts";
import {
  allLabel, allPlace, factFor, hrefOf, markOf, onHome, openPlace, parseRunning, readHanded, rowAttrs, rowReport,
  shownSessions,
} from "./running-model.ts";
import type { Facts, Place, Running, RunningEntry } from "./running-model.ts";

const TAG = "moxi-launcher-running";
/** On the phone, how often the row reads `/api/running` again while the document is shown. */
const POLL_MS = 30_000;

export class LauncherRunning extends LitElement {
  static styles = css`
    :host { display: block; min-width: 0; }
    * { box-sizing: border-box; }
    a { color: var(--moxi-text-dim); text-decoration: none; }
    a:hover { text-decoration: underline; }
    :focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: 2px; }
    .foot { padding: 6px 0 2px; font-size: 13px; line-height: 18px; }
    .s { display: flex; align-items: flex-start; gap: 10px; min-width: 0; }
    .s moxi-ui-row { flex: 1; min-width: 0; }
    .s moxi-ui-harness { margin-top: 7px; }
    .s moxi-ui-rail { flex: none; margin-top: 13px; }
  `;

  static properties = {
    open: { type: Boolean, reflect: true },
    needsDrawn: { type: Boolean, attribute: "needs-drawn" },
    facts: { attribute: false },
    value: { state: true },
  };

  open = false;
  needsDrawn = false;
  /** Other modules' facts about sessions, as Home hands them; read by `readHanded`. */
  facts: unknown = null;
  value: Running | null = null;
  #stop: (() => void) | null = null;
  #timer: ReturnType<typeof setInterval> | undefined;
  #shown = (): void => {
    if (document.visibilityState === "visible") void this.#read();
  };

  connectedCallback(): void {
    super.connectedCallback();
    if (!gateway()) this.#stop = subscribe("launcher", "running", (data) => this.#take(data));
    else this.#timer = setInterval(this.#shown, POLL_MS);
    document.addEventListener("visibilitychange", this.#shown);
    void this.#read();
  }

  disconnectedCallback(): void {
    super.disconnectedCallback();
    this.#stop?.();
    this.#stop = null;
    clearInterval(this.#timer);
    this.#timer = undefined;
    document.removeEventListener("visibilitychange", this.#shown);
  }

  protected updated(changed: PropertyValues<this>): void {
    if (changed.has("open") || changed.has("value") || changed.has("facts") || changed.has("needsDrawn")) {
      this.#report();
    }
  }

  #take(data: unknown): void {
    const value = parseRunning(data);
    if (value === null) return;
    this.value = value;
  }

  async #read(): Promise<void> {
    const answer = await api("launcher", "api/running");
    if (answer.status === 200 && this.isConnected) this.#take(answer.data);
  }

  /** Tells Home the row's line. */
  #report(): void {
    this.dispatchEvent(new CustomEvent("moxi-home-row", {
      detail: rowReport(this.value, times, { desk: !gateway(), open: this.open, sessions: installed("sessions"),
                                             facts: readHanded(this.facts), drawn: this.needsDrawn }),
      bubbles: true, composed: true,
    }));
  }

  render() {
    const value = this.value;
    if (!this.open || value === null || value.state !== "up" || value.count === 0) return nothing;
    const desk = !gateway();
    const sessions = installed("sessions");
    const all = allPlace(sessions, installed("turns"));
    const facts = readHanded(this.facts);
    return html`
      ${repeat(shownSessions(value, { drawn: this.needsDrawn }), (entry) => entry.request_id,
               (entry) => this.#row(entry, desk, sessions, facts))}
      ${desk || !onHome(all) ? html`<div class="foot"><a href=${hrefOf(all)}
        @click=${(event: MouseEvent) => this.#go(event, all)}>${allLabel(value)}</a></div>` : nothing}`;
  }

  #row(entry: RunningEntry, desk: boolean, sessions: boolean, facts: Facts) {
    const fact = factFor(entry, facts);
    const row = rowAttrs(entry, times, desk, fact);
    const mark = markOf(entry, fact);
    const opens = openPlace(entry, sessions);
    return html`<div class="s"><moxi-ui-harness name=${entry.harness} label=${entry.harness_name}
        model=${entry.model ?? nothing}></moxi-ui-harness>${mark === null ? nothing
      : html`<moxi-ui-rail size="small" data-mark=${mark.mark}><moxi-ui-mark quiet
        state=${mark.mark === "working" ? "owed" : "none"} ?moving=${mark.mark === "working"}
        label=${mark.words}></moxi-ui-mark></moxi-ui-rail>`}<moxi-ui-row data-request=${entry.request_id}
        title=${row.title} name=${row.name} where=${row.where ?? nothing}
        fact=${row.fact ?? nothing} ?fact-heavy=${row.factHeavy} lead=${row.lead ?? nothing}
        ?lead-heavy=${row.leadHeavy} time=${row.time ?? nothing} said-by=${row.saidBy ?? nothing}
        rest=${row.rest ?? nothing}>${desk
      ? html`<a slot="acts" href=${hrefOf(opens)} @click=${(event: MouseEvent) => this.#go(event, opens)}>Open</a>`
      : nothing}</moxi-ui-row></div>`;
  }

  #go(event: MouseEvent, where: Place): void {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    go(where, { navigate, setAddress });
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, LauncherRunning);
