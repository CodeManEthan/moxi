import { css, html, LitElement, nothing } from "lit";
import type { PropertyValues } from "lit";
import { property, state } from "lit/decorators.js";
import { repeat } from "lit/directives/repeat.js";
import { api, navigate } from "/m/ui/client.js";
import type { ToggleChange } from "/m/ui/client.js";

import { bounded } from "./agents-model.ts";
import {
  countAnswer, countOff, CountRequests, countedRows, firstRows, HOME_WORDS, ownWords, pressOff,
  problemWords, roomWords, rowWords, textsAnswer, totalWords, unlistedWords,
} from "./start-cost-model.ts";
import type { Count, CountAnswer, OffList, StartLaunch, StartName, StartRow, TextsAnswer } from "./start-cost-model.ts";

const TAG = "moxi-launcher-start-cost";
const READ_LIMIT_MS = 10_000;
const SETTINGS_ROUTE = "settings/turns";

export interface StartTextOffChange {
  off: OffList;
}

export class LauncherStartCost extends LitElement {
  static styles = css`
    :host { display: block; min-width: 0; container-type: inline-size; color: var(--moxi-text); font-size: 13px; }
    section { margin: 12px 0; border: 1px solid var(--moxi-border); border-radius: 6px; padding: 10px 12px;
      overflow-wrap: anywhere; }
    .heading { display: flex; justify-content: space-between; flex-wrap: wrap; gap: 4px 12px; }
    h4 { margin: 0; font: inherit; font-weight: 600; }
    p { margin: 4px 0 0; }
    p:empty { display: none; }
    .quiet, .note { color: var(--moxi-text-dim); }
    .total { font-weight: 600; margin-top: 6px; }
    .rows { list-style: none; margin: 8px 0; padding: 0; }
    .row { display: grid; align-items: center; column-gap: 10px; row-gap: 2px; padding: 5px 0;
      grid-template-columns: var(--cost-columns, 36px minmax(0, 1fr) 72px minmax(0, 6em) minmax(0, 1.4fr));
      grid-template-areas: var(--cost-areas, "switch name meter figure note");
      border-top: 1px solid var(--moxi-border); }
    .row > * { min-width: 0; }
    .switch { grid-area: switch; }
    .name { grid-area: name; font-weight: 600; }
    .meter { grid-area: meter; display: var(--cost-wide, inline-flex); }
    .figure { grid-area: figure; font-variant-numeric: tabular-nums; }
    .note { grid-area: note; }
    .own { margin-top: 8px; }
    .own-detail { margin-left: 12px; }
    .wide { display: var(--cost-wide, inline); }
    .pending .figure, .pending .meter, .pending .number, .pending .total { opacity: .6; }
    a { color: var(--moxi-accent); }
    button { font: inherit; color: var(--moxi-text); background: var(--moxi-bg-raised);
      border: 1px solid var(--moxi-border-strong); border-radius: 6px; min-height: 30px;
      margin-top: 6px; padding: 0 12px; cursor: pointer; }
    button:hover:not(:disabled) { background: var(--moxi-bg-hover); }
    button:disabled { opacity: .6; cursor: default; }
    :focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: 2px; }
    .sr-only { position: absolute; width: 1px; height: 1px; padding: 0; overflow: hidden;
      clip-path: inset(50%); white-space: nowrap; }

    @media (max-width: 720px) {
      section { --cost-columns: minmax(0, 1fr) minmax(0, 6em) 36px;
        --cost-areas: "name figure switch" "note note switch"; --cost-wide: none; }
    }
    @container (width < 520px) {
      section { --cost-columns: minmax(0, 1fr) minmax(0, 6em) 36px;
        --cost-areas: "name figure switch" "note note switch"; --cost-wide: none; }
    }
  `;

  @property({ attribute: false }) launch: StartLaunch | null = null;
  @property({ attribute: false }) own: OffList = null;
  @property({ type: Boolean }) newName = false;
  @property({ type: Boolean }) disabled = false;

  @state() private texts: TextsAnswer | null = null;
  @state() private counted: CountAnswer | null = null;
  @state() private rows: StartRow[] = [];
  @state() private pending = false;
  @state() private namedCount = false;

  #readSerial = 0;
  #readingTexts = false;
  #launchMark = "";
  #offMark = "";
  #requests = new CountRequests(
    async (body) => countAnswer((await api("launcher", "api/start-count", body)).data),
    (answer) => this.#answered(answer),
  );

  connectedCallback(): void {
    super.connectedCallback();
    void this.#readTexts();
  }

  disconnectedCallback(): void {
    super.disconnectedCallback();
    this.#readSerial += 1;
    this.#requests.clear();
  }

  protected willUpdate(changed: PropertyValues<this>): void {
    if (this.#readingTexts || this.texts?.state !== "up") return;
    const launchMark = JSON.stringify(this.launch);
    if (this.launch === null) {
      if (launchMark !== this.#launchMark) {
        this.#launchMark = launchMark;
        this.#requests.clear();
        this.pending = false;
        this.counted = null;
        this.rows = firstRows(this.texts.names);
      }
    } else if (launchMark !== this.#launchMark || JSON.stringify(this.own) !== this.#offMark
               || changed.has("newName")) {
      this.#ask("launch");
    }
  }

  async #readTexts(): Promise<void> {
    const serial = ++this.#readSerial;
    this.#readingTexts = true;
    this.pending = true;
    if (this.texts?.state === "error") this.texts = null;
    const response = await bounded(api("launcher", "api/start-texts"), READ_LIMIT_MS);
    if (serial !== this.#readSerial) return;
    const previousNames = this.texts?.state === "up" ? this.texts.names : [];
    this.texts = textsAnswer(response?.data);
    this.#readingTexts = false;
    this.pending = false;
    if (this.texts.state === "error") {
      this.counted = null;
      this.rows = [];
      return;
    }
    this.#refreshRows(previousNames, this.texts.names);
    this.#ask("now");
  }

  #refreshRows(previousNames: readonly StartName[], names: readonly StartName[]): void {
    const previous = this.rows;
    const added = new Map(firstRows(names).map((row) => [row.key, row]));
    const removed = new Set(previousNames.map(({ name }) => name).filter((name) => !added.has(name)));
    const kept = previous.filter((row) => !removed.has(row.name));
    for (const row of kept) added.delete(row.key);
    this.rows = [...kept, ...added.values()];
    this.#keepFocus(previous);
  }

  /** Asked with the list the switches show. A null own is the defaults' list. */
  #ask(reason: "launch" | "now"): void {
    if (this.#readingTexts || this.launch === null || this.texts?.state !== "up") return;
    this.#launchMark = JSON.stringify(this.launch);
    this.#offMark = JSON.stringify(this.own);
    this.pending = true;
    this.#requests.ask(this.launch, countOff(this.own, this.texts.off), reason);
  }

  #answered(answer: CountAnswer): void {
    const previous = this.rows;
    if (answer.state === "up") this.rows = countedRows(previous, answer.rows);
    this.pending = false;
    this.counted = answer;
    this.namedCount = this.newName;
    this.#keepFocus(previous);
  }

  #keepFocus(previous: readonly StartRow[]): void {
    const focus = this.shadowRoot?.activeElement as HTMLElement | null;
    const key = focus?.dataset.rowSwitch;
    if (key === undefined) return;
    const position = previous.findIndex((row) => row.key === key);
    const following = [...previous.slice(position + 1).map((row) => row.key),
                       ...this.rows.filter((row) => !previous.some((old) => old.key === row.key)).map((row) => row.key)];
    void this.updateComplete.then(() => {
      const active = this.shadowRoot?.activeElement;
      if (active && active !== focus) return;
      if (focus?.isConnected && focus.tabIndex >= 0) return;
      const root = this.getRootNode();
      const outerFocus = root instanceof ShadowRoot ? root.activeElement : document.activeElement;
      if (outerFocus !== this && document.activeElement !== document.body) return;
      const switches = Array.from(this.renderRoot.querySelectorAll<HTMLElement>("[data-row-switch]"))
        .filter((one) => one.tabIndex >= 0);
      const next = following.map((one) => switches.find((control) => control.dataset.rowSwitch === one)).find(Boolean);
      (next ?? switches.at(-1) ?? this.renderRoot.querySelector<HTMLElement>("h4"))?.focus();
    });
  }

  #press(row: StartRow, event: CustomEvent<ToggleChange>): void {
    if (this.texts?.state !== "up" || this.disabled || row.fixed !== null || this.#locked(row)) return;
    if (event.detail.on === this.#isOn(row)) return;
    this.own = pressOff(this.texts.off, this.own, row.name);
    const detail: StartTextOffChange = { off: this.own };
    this.dispatchEvent(new CustomEvent("moxi-start-text-off", { detail, bubbles: true, composed: true }));
    this.#ask("now");
  }

  #isOn(row: StartRow): boolean {
    const defaults = this.texts?.state === "up" ? this.texts.off : [];
    return !(this.own ?? defaults).includes(row.name);
  }

  #locked(row: StartRow): boolean {
    return this.counted?.state === "up" && row.cost?.is_locked === true;
  }

  #row(row: StartRow, position: number, { showFigures, total }: { showFigures: boolean; total: number | null }) {
    const hasSwitch = row.fixed === null;
    const isOn = this.#isOn(row);
    const followsSwitch = hasSwitch || row.cost?.kind === "text";
    const switchOff = this.counted?.state === "error" && followsSwitch ? !isOn : undefined;
    const { figure, tokens, note } = rowWords(row, { switchOff });
    const hasFigure = showFigures && figure !== "";
    const hasMeter = hasFigure && tokens !== null && total !== null && total > 0;
    const by = [hasFigure ? `figure-${position}` : "", note ? `note-${position}` : ""].filter(Boolean).join(" ");
    return html`<li class="row" data-row=${row.key}>
      ${hasSwitch ? html`<moxi-ui-toggle class="switch" data-row-switch=${row.key} label=${row.label}
        aria-describedby=${by || nothing} ?on=${isOn} ?disabled=${this.disabled || this.#locked(row)}
        @moxi-toggle-change=${(event: CustomEvent<ToggleChange>) => this.#press(row, event)}></moxi-ui-toggle>` : nothing}
      <span class="name">${row.label}</span>
      ${hasMeter ? html`<moxi-ui-meter class="meter" aria-hidden="true" value=${tokens} max=${total}></moxi-ui-meter>` : nothing}
      ${hasFigure ? html`<span class="figure" id="figure-${position}">${figure}${tokens === null
        ? nothing : html`<span class="sr-only"> tokens</span>`}</span>` : nothing}
      ${note ? html`<span class="note" id="note-${position}">${note}</span>` : nothing}
    </li>`;
  }

  #countDetails(count: Count) {
    const unlisted = unlistedWords(count);
    const own = count.own === null ? null : ownWords(count.own);
    return html`
      ${unlisted ? html`<p class="quiet">${unlisted}
        <a href="/m/ui/${SETTINGS_ROUTE}" @click=${(event: MouseEvent) => {
          if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
          event.preventDefault();
          navigate("ui", SETTINGS_ROUTE);
        }}>Change it in Settings</a></p>` : nothing}
      ${count.is_home ? html`<p class="quiet">${HOME_WORDS}</p>` : nothing}
      ${own === null ? nothing : html`<div class="own number">
        <p>${own.line}</p>
        ${own.scopes ? html`<p class="quiet own-detail">${own.scopes}</p>` : nothing}
        ${count.own?.reasons.map((reason) => html`<p class="quiet own-detail">${reason}</p>`)}
      </div>`}
      <p class="quiet">${count.not_counted} ${count.estimate}</p>
    `;
  }

  render() {
    const count = this.counted?.state === "up" ? this.counted : null;
    const textsProblem = this.texts?.state === "error" ? problemWords(this.texts, "texts") : null;
    const countProblem = this.counted?.state === "error" ? problemWords(this.counted, "count") : null;
    const showRows = this.texts?.state === "up" && (countProblem?.retry ?? true);
    const showFigures = showRows && countProblem === null && this.launch !== null;
    const showTotal = this.texts === null || showFigures;
    const room = count === null ? null : roomWords(count);
    return html`<section role="group" aria-labelledby="heading" class=${count && this.pending ? "pending" : ""}>
      <div class="heading">
        <h4 id="heading" tabindex="-1">At its start</h4>
        ${count?.harness_name ? html`<span class="quiet">on ${count.harness_name}</span>` : nothing}
      </div>
      <p class="total" role="status">${showTotal ? totalWords(count, { newName: this.namedCount }) : nothing}</p>
      ${room === null ? nothing : html`<p class="quiet number">${room.lead}${room.wide
        ? html`<span class="wide">${room.wide}</span>${room.room}<span class="wide">${room.tail}</span>` : nothing}</p>`}
      ${textsProblem === null ? nothing : html`<p class="quiet">${textsProblem.message}</p>
        ${textsProblem.retry ? html`<button type="button" @click=${() => void this.#readTexts()}>Try again</button>` : nothing}`}
      ${countProblem === null ? nothing : countProblem.retry ? html`
        <moxi-ui-notice kind="failure" summary=${countProblem.message} cause=${countProblem.cause ?? nothing}></moxi-ui-notice>
        <button type="button" ?disabled=${this.pending} @click=${() => this.#ask("now")}>Try again</button>`
        : html`<p class="quiet">${countProblem.message}</p>`}
      ${showRows && this.rows.length ? html`<ul class="rows">${repeat(this.rows, (row) => row.key,
        (row, position) => this.#row(row, position, { showFigures, total: count?.total_tokens ?? null }))}</ul>` : nothing}
      ${count === null ? nothing : this.#countDetails(count)}
    </section>`;
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, LauncherStartCost);
