// <moxi-launcher-running>: the phone's Sessions row on Home. It says how many launched
// sessions run now, and reports that to Home with a `moxi-home-row` event, held open, with
// an item per uncovered session and a count per harness; with nothing running it reports
// null and Home shows no row. Home sets the attribute `open` while it shows the row opened:
// then it lists the first four sessions in the row's order, each as a `<moxi-ui-row>`, led
// by ui's `<moxi-ui-harness>` mark of its harness, and `All sessions (N)` under them.
//
// Home sets the property `facts`, other modules' facts about sessions by each session's
// claim: a typed name takes the place of the launcher's, and a session in a turn or idle
// gets ui's `<moxi-ui-mark>` beside its harness mark, with the state's word leading its
// second line.
//
// On the phone, which has no stream, it reads `/api/running` each time it is connected,
// each time the document is shown again and every `POLL_MS` while it is shown. Its rows
// carry no time, no message and no act. `All sessions` goes to sessions' list, else to
// turns' Live sessions; with neither installed the row has no `All sessions`. The row's
// words are worked out in `running-model.ts`.
//
// At the desk the sessions are the tool boxes' (`tools.ts`): there it reads nothing, follows
// nothing and reports null.

import { css, html, LitElement, nothing } from "lit";
import type { PropertyValues } from "lit";
import { repeat } from "lit/directives/repeat.js";
import { api, gateway, installed, navigate, setAddress, times } from "/m/ui/client.js";

import { go } from "./go.ts";
import {
  allLabel, allPlace, factFor, hrefOf, markOf, onHome, parseRunning, readHanded, rowAttrs, rowReport, shownSessions,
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
    facts: { attribute: false },
    value: { state: true },
  };

  open = false;
  /** Other modules' facts about sessions, as Home hands them; read by `readHanded`. */
  facts: unknown = null;
  value: Running | null = null;
  #timer: ReturnType<typeof setInterval> | undefined;
  #shown = (): void => {
    if (document.visibilityState === "visible") void this.#read();
  };

  connectedCallback(): void {
    super.connectedCallback();
    if (!gateway()) {
      this.#report();
      return;
    }
    this.#timer = setInterval(this.#shown, POLL_MS);
    document.addEventListener("visibilitychange", this.#shown);
    void this.#read();
  }

  disconnectedCallback(): void {
    super.disconnectedCallback();
    clearInterval(this.#timer);
    this.#timer = undefined;
    document.removeEventListener("visibilitychange", this.#shown);
  }

  protected updated(changed: PropertyValues<this>): void {
    if (changed.has("open") || changed.has("value") || changed.has("facts")) this.#report();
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

  /** Tells Home the row's line: the phone's, and null at the desk. */
  #report(): void {
    this.dispatchEvent(new CustomEvent("moxi-home-row", {
      detail: gateway() ? rowReport(this.value, times, { facts: readHanded(this.facts) }) : null,
      bubbles: true, composed: true,
    }));
  }

  render() {
    const value = this.value;
    if (!gateway() || !this.open || value === null || value.state !== "up" || value.count === 0) return nothing;
    const all = allPlace(installed("sessions"), installed("turns"));
    const facts = readHanded(this.facts);
    return html`
      ${repeat(shownSessions(value), (entry) => entry.request_id, (entry) => this.#row(entry, facts))}
      ${!onHome(all) ? html`<div class="foot"><a href=${hrefOf(all)}
        @click=${(event: MouseEvent) => this.#go(event, all)}>${allLabel(value)}</a></div>` : nothing}`;
  }

  #row(entry: RunningEntry, facts: Facts) {
    const fact = factFor(entry, facts);
    const row = rowAttrs(entry, times, false, fact);
    const mark = markOf(entry, fact);
    return html`<div class="s"><moxi-ui-harness name=${entry.harness} label=${entry.harness_name}
        model=${entry.model ?? nothing}></moxi-ui-harness>${mark === null ? nothing
      : html`<moxi-ui-rail size="small" data-mark=${mark.mark}><moxi-ui-mark quiet
        state=${mark.mark === "working" ? "owed" : "none"} ?moving=${mark.mark === "working"}
        label=${mark.words}></moxi-ui-mark></moxi-ui-rail>`}<moxi-ui-row data-request=${entry.request_id}
        title=${row.title} name=${row.name} where=${row.where ?? nothing}
        fact=${row.fact ?? nothing} ?fact-heavy=${row.factHeavy} lead=${row.lead ?? nothing}
        ?lead-heavy=${row.leadHeavy} time=${row.time ?? nothing} said-by=${row.saidBy ?? nothing}
        rest=${row.rest ?? nothing}></moxi-ui-row></div>`;
  }

  #go(event: MouseEvent, where: Place): void {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    go(where, { navigate, setAddress });
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, LauncherRunning);
