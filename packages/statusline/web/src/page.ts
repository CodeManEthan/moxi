// <moxi-statusline-page route="...">: statusline's page, in the kit's frame (`kitStyles`):
// the page's column, `.moxi-page`, and from top to bottom:
//
// - The header: the title, `Status line`; under it the summary line (`5 items on the line
//   · 4 off`, each number in the text colour) and the page's sentence, dim. At its right,
//   only while the draft has changes, how many settings it changes, Save and Discard.
//   What Save, Discard or an act answered stands under the header.
// - Four sections, each a heading over one box: the Preview, the line rendered by the real
//   command over a sample input; The line, its items in Row 1, Row 2 and Off, each a line
//   with a switch, and up and down buttons on a row; the line's Options; and Claude Code's
//   status line with the acts on it.
//
// Every change goes into a draft; the preview renders the draft at once. The config is
// written only when the person presses Save, and Discard drops the draft. A problem is a
// failure notice where it stands: the config's under the header, the draft's and the
// preview's in Preview, Claude Code's in its section.
//
// It reads `/api/state`, then previews the draft through `/api/preview`; the page root
// counts that first preview as out from when the page is placed until it is drawn.

import { css, html, LitElement, nothing } from "lit";
import { live } from "lit/directives/live.js";
import { repeat } from "lit/directives/repeat.js";
import { api, kitStyles, readLater } from "/m/ui/client.js";

import { moveDown, moveUp, turnOff, turnOn } from "./draft.ts";
import type { Key, Values } from "./draft.ts";
import { classes, runs } from "./sgr.ts";
import { Sync } from "./sync.ts";
import type { Message } from "./sync.ts";
import { answerView, drawnBy, HOLD, OPTION_LABELS, pageView, timeText } from "./views.ts";
import type { Count, ItemView, PageView } from "./views.ts";

const TAG = "moxi-statusline-page";
const MODULE = "statusline";
/** Milliseconds a change waits for the next before the draft is previewed. */
const SETTLE_MS = 120;
const LEDE = "The line Claude Code shows under its prompt: pick the items, put them in order and see it as it "
  + "would look. Nothing is written until you press Save.";

// What the kit leaves to the page: the preview's terminal colours, the lists' lines and
// their switches, the options' lines and fields. Colour from the theme's tokens alone.
const STYLES = css`
  :host { display: block; min-width: 0; }
  * { box-sizing: border-box; outline-color: var(--moxi-accent); }
  h2, h3 { margin: 0; }
  p { margin: 0; overflow-wrap: anywhere; }
  code { font-family: var(--moxi-font-mono); font-size: var(--moxi-font-size-sm); overflow-wrap: anywhere; }
  /* The title's block takes the room left of the draft's acts, which stay at the right. */
  .moxi-header > :first-child { flex: 1 1 20em; }
  .moxi-header-acts { flex: none; }
  .lede { margin-top: var(--moxi-space-1); color: var(--moxi-text-dim); font-size: var(--moxi-font-size-sm); }
  .dim { color: var(--moxi-text-dim); font-size: var(--moxi-font-size-sm); }
  .moxi-header-acts [data-count] { color: var(--moxi-text-dim); font-size: var(--moxi-font-size-sm); }
  .answer { display: flex; align-items: baseline; gap: var(--moxi-space-2); margin: 0 0 var(--moxi-space-5);
            font-size: var(--moxi-font-size-sm); overflow-wrap: anywhere; }
  .answer.warning { font-weight: 600; }
  .answer moxi-ui-icon, .answer moxi-ui-mark { flex: none; align-self: center; }
  .top { display: block; margin: 0 0 var(--moxi-space-5); }
  moxi-ui-notice { display: block; }
  .moxi-box > moxi-ui-notice { margin: 0 var(--moxi-space-3) var(--moxi-space-3); }

  .preview { padding: var(--moxi-space-3); display: grid; gap: var(--moxi-space-2); }
  .line { margin: 0; padding: 8px 10px; border-radius: var(--moxi-radius); background: var(--moxi-bg-sunken);
          font-family: var(--moxi-font-mono); font-size: var(--moxi-font-size-sm); white-space: pre-wrap;
          overflow-wrap: anywhere; min-height: 2.6em; }
  .line[data-state=pending] { opacity: 0.6; }
  .line .b { font-weight: 600; }
  .line .d { opacity: 0.65; }
  .c31 { color: var(--moxi-error); }
  .c32 { color: var(--moxi-ok); }
  .c33 { color: var(--moxi-warn); }
  .c34 { color: var(--moxi-accent); }
  .c35 { color: var(--moxi-launching); }
  .c36 { color: var(--moxi-series-1); }
  .c37 { color: var(--moxi-text); }
  .notes { display: grid; gap: 2px; }

  .moxi-group h3 { font-size: inherit; font-weight: 600; }
  .moxi-box > .moxi-group:first-child { border-radius: var(--moxi-radius-lg) var(--moxi-radius-lg) 0 0; }
  .moxi-group + .moxi-group, ul + .moxi-group, .empty + .moxi-group { border-top: 1px solid var(--moxi-border); }
  ul { margin: 0; padding: 0; list-style: none; min-width: 0; }
  li, .option { display: flex; flex-wrap: wrap; align-items: center; gap: var(--moxi-space-1) var(--moxi-space-3);
                min-width: 0; min-height: var(--moxi-row-height); padding: var(--moxi-space-1) var(--moxi-space-3); }
  li + li, .option + .option { border-top: 1px solid var(--moxi-border); }
  /* An item's label, then its show name or summary in the same flow, wrapping under it. */
  li .what { flex: 1 1 0; min-width: 0; overflow-wrap: anywhere; }
  li .what > * + * { margin-left: var(--moxi-space-2); }
  .option .name { flex: 1 1 12em; min-width: 0; display: flex; flex-wrap: wrap; align-items: baseline;
                  gap: 2px var(--moxi-space-2); }
  li .moves { display: flex; gap: var(--moxi-space-1); margin-left: auto; }
  .empty { padding: var(--moxi-space-2) var(--moxi-space-3); color: var(--moxi-text-dim); font-size: var(--moxi-font-size-sm); }

  .moxi-button:disabled, input:disabled { cursor: not-allowed; opacity: 0.6; }
  .moxi-button:disabled:hover { background: var(--moxi-bg-raised); }
  .moxi-button.moxi-primary:disabled:hover { background: var(--moxi-accent); }
  .moxi-button.moxi-quiet:disabled:hover { background: none; }
  .move { min-width: 26px; }
  button.key { padding: 0 4px; border: none; border-radius: var(--moxi-radius); background: none;
               color: var(--moxi-text-dim); font-family: var(--moxi-font-mono); font-size: var(--moxi-font-size-sm);
               overflow-wrap: anywhere; text-align: left; cursor: pointer; }
  button.key:hover { background: var(--moxi-bg-hover); }
  button.key:focus-visible, input:focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: 1px; }
  .switch { min-width: 4.4em; justify-content: flex-start; }
  .switch::before { content: ""; display: inline-block; flex: none; width: 0.8em; height: 0.8em;
                    border: 1px solid var(--moxi-border-strong); border-radius: 50%; }
  .switch.on::before { background: var(--moxi-selected); border-color: var(--moxi-selected); }
  input { box-sizing: border-box; height: 36px; min-width: 0; max-width: 100%; padding: 0 var(--moxi-space-3);
          border: 1px solid var(--moxi-border-strong); border-radius: var(--moxi-radius); background: var(--moxi-bg-raised);
          color: var(--moxi-text); font: inherit; }
  input[type=text] { flex: 0 1 10em; font-family: var(--moxi-font-mono); }
  input[type=number] { width: 6em; }

  .claude { display: grid; gap: var(--moxi-space-3); padding: var(--moxi-space-3); }
  .acts { display: flex; flex-wrap: wrap; align-items: center; gap: var(--moxi-space-2); }
`;

/** The summary line's counts, each number in the text colour. */
function summary(counts: Count[]) {
  return counts.map((count, i) => html`${i > 0 ? " · " : nothing}<b>${count.count}</b> ${count.words}`);
}

export class StatuslinePage extends LitElement {
  static styles = [kitStyles, STYLES];

  static properties = {
    route: { type: String },
  };

  route = "";
  #sync: Sync | null = null;
  /** Cancels the preview waiting to be asked for. */
  #cancelPreview = (): void => {};
  #pending = false;
  #copied: string | null = null;
  #focused = (): void => {
    void this.#sync?.refocus();
  };
  #shown = (): void => {
    if (document.visibilityState === "visible") void this.#sync?.refocus();
  };

  connectedCallback(): void {
    super.connectedCallback();
    const sync = new Sync((path, body) => api(MODULE, path, body), () => {
      this.#pending = false;
      this.requestUpdate();
    });
    this.#sync = sync;
    // The page root counts the first preview as a read out from now, through the config's
    // read, until the preview is drawn, so the page never settles on an empty Preview.
    this.#cancelPreview = readLater(() => sync.read().then(() => sync.previewNow()), 0);
    window.addEventListener("focus", this.#focused);
    document.addEventListener("visibilitychange", this.#shown);
  }

  disconnectedCallback(): void {
    super.disconnectedCallback();
    this.#sync = null;
    this.#cancelPreview();
    window.removeEventListener("focus", this.#focused);
    document.removeEventListener("visibilitychange", this.#shown);
  }

  /** Puts a change in the draft and previews it once changes settle. */
  #change<K extends Key>(key: K, value: Values[K]): void {
    const sync = this.#sync;
    if (sync?.draft == null) return;
    sync.draft.set(key, value);
    sync.message = null;
    this.#pending = true;
    this.requestUpdate();
    // The page root counts the preview as out from the change, so a press waits for the
    // lines it draws.
    this.#cancelPreview();
    this.#cancelPreview = readLater(() => sync.previewNow(), SETTLE_MS);
  }

  #show(edit: (show: string[], drawn: (item: string) => boolean) => string[]): void {
    const sync = this.#sync;
    if (sync?.draft == null || sync.state === null) return;
    this.#change("show", edit(sync.draft.values().show, drawnBy(sync.state)));
  }

  async #copy(key: string): Promise<void> {
    try {
      await navigator.clipboard.writeText(key);
      this.#copied = key;
    } catch {
      this.#copied = `!${key}`;
    }
    this.requestUpdate();
  }

  render() {
    const sync = this.#sync;
    if (sync === null || sync.gone) return nothing;
    const view = sync.state === null || sync.draft === null ? null : pageView(sync.state, sync.draft);
    const head = html`<div class="moxi-header" data-part="header">
      <div>
        <h1 class="moxi-title">Status line</h1>
        ${view !== null ? html`<p class="moxi-summary" data-line="summary">${summary(view.summary)}</p>` : nothing}
        <p class="lede">${LEDE}</p>
      </div>
      ${view?.dirty ? this.#draftActs(view, sync) : nothing}
    </div>
    ${sync.message ? this.#answer(sync.message) : nothing}`;
    if (sync.state === null || view === null) {
      return html`<div class="moxi-page">${head}<div data-state=${sync.failure ? "failed" : "loading"}>${sync.failure
        ? html`<moxi-ui-notice class="top" kind="failure" data-problem="read" summary=${sync.failure}></moxi-ui-notice>`
        : html`<p class="dim">Reading the config…</p>`}</div></div>`;
    }
    return html`<div class="moxi-page">${head}
      <div data-state="up">
        ${view.problem ? html`<moxi-ui-notice class="top" kind="failure" data-problem="config"
          summary=${view.problem}></moxi-ui-notice>` : nothing}
        ${this.#preview(sync)}
        ${this.#lists(view, sync)}
        ${this.#options(view)}
        ${this.#claude(view, sync)}
      </div>
    </div>`;
  }

  /** The header's acts while the draft has changes: the count, Save and Discard. */
  #draftActs(view: PageView, sync: Sync) {
    const editable = view.editable && !sync.busy;
    return html`<div class="moxi-header-acts" data-part="draft">
      <span data-count>${view.countText}</span>
      <button type="button" class="moxi-button moxi-primary" data-action="save"
        ?disabled=${!editable || sync.refused !== null} @click=${() => void sync.save()}>Save</button>
      <button type="button" class="moxi-button moxi-quiet" data-action="discard" ?disabled=${sync.busy}
        @click=${() => sync.discard()}>Discard</button>
    </div>`;
  }

  /** What an act answered: the done mark and its words, a warning's words at 600 after the
   * problem icon, or a failure notice. */
  #answer(message: Message) {
    const answer = answerView(message);
    if (answer.look === "failure") {
      return html`<moxi-ui-notice class="top" kind="failure" data-message=${answer.kind} role="status"
        summary=${answer.text}></moxi-ui-notice>`;
    }
    return html`<p class="answer ${answer.look}" data-message=${answer.kind} role="status">${answer.look === "done"
      ? html`<moxi-ui-mark plain state="done"></moxi-ui-mark>` : html`<moxi-ui-icon name="problem"></moxi-ui-icon>`}<span
      >${answer.text}</span></p>`;
  }

  /** A section: its heading, what stands beside it, and its one box. */
  #section(part: string, title: string, beside: unknown, box: unknown, boxClass = "") {
    return html`<section class="moxi-section" data-part=${part} aria-labelledby=${`h-${part}`}>
      <div class="moxi-section-head"><h2 id=${`h-${part}`}>${title}</h2>${beside}</div>
      <div class="moxi-box ${boxClass}">${box}</div>
    </section>`;
  }

  #key(key: string) {
    const said = this.#copied === key ? "copied" : this.#copied === `!${key}` ? "select it to copy" : null;
    return html`<button class="key" type="button" data-copy=${key} title="Copy ${key}"
      @click=${() => void this.#copy(key)}>${key}</button>${said ? html`<span class="dim">${said}</span>` : nothing}`;
  }

  #preview(sync: Sync) {
    const shown = sync.preview;
    // A config that can't be read shows the line Claude Code prints for it, marked apart
    // from a rendered preview.
    const state = sync.state?.problem ? "unreadable" : this.#pending ? "pending" : sync.refused ? "refused"
      : shown?.problem ? "failed" : shown ? "up" : "pending";
    return this.#section("preview", "Preview", nothing, html`
      <pre class="line" data-state=${state}>${sync.refused === null && shown !== null
        ? shown.lines.map((line, i) => html`${i ? "\n" : ""}${runs(line).map((run) => html`<span class=${classes(run)}>${run.text}</span>`)}`)
        : nothing}</pre>
      ${sync.refused ? html`<moxi-ui-notice kind="failure" data-problem="draft"
        summary=${`This draft can't be saved: ${sync.refused}`}></moxi-ui-notice>` : nothing}
      ${shown?.problem ? html`<moxi-ui-notice kind="failure" data-problem="preview" summary=${shown.problem}></moxi-ui-notice>`
        : nothing}
      ${sync.refused === null && shown !== null ? html`
        <p class="dim" data-time>${timeText(shown.ms)}</p>
        ${shown.notes.length ? html`<div class="notes">${shown.notes.map((note) => html`<p class="dim" data-note>${note}</p>`)}</div>` : nothing}` : nothing}`,
      "preview");
  }

  #lists(view: PageView, sync: Sync) {
    const editable = view.editable && !sync.busy;
    const [first, second] = view.rows;
    const heading = (title: string, count: number) => html`<div class="moxi-group"><h3>${title}</h3><span
      class="moxi-chip moxi-count" data-line="count">${count}</span></div>`;
    return this.#section("lists", "The line", this.#key("show"), html`
      ${heading("Row 1", first.length)}
      ${this.#list(first, "row1", true, editable)}
      ${heading("Row 2", second.length)}
      ${second.length ? this.#list(second, "row2", true, editable)
        : html`<p class="empty" data-list="row2">Empty. Move an item down from the end of row 1 to start it.</p>`}
      ${heading("Off", view.off.length)}
      ${view.off.length ? this.#list(view.off, "off", false, editable)
        : html`<p class="empty" data-list="off">Every item is on the line.</p>`}`);
  }

  #list(items: ItemView[], name: string, on: boolean, editable: boolean) {
    return html`<ul data-list=${name}>${repeat(items, (item) => item.name, (item) => html`
      <li data-item=${item.name}>
        <button type="button" class="moxi-button moxi-small switch ${on ? "on" : ""}" role="switch"
          aria-checked=${on ? "true" : "false"}
          aria-label="${on ? "Turn off" : "Turn on"} ${item.label}" ?disabled=${!editable}
          @click=${() => this.#show((show, drawn) => on ? turnOff(show, item.name, drawn) : turnOn(show, item.name, drawn))}>${on ? "On" : "Off"}</button>
        <span class="what"><span>${item.label}</span>${item.detail ? html`<span class="dim">${item.module ? item.detail : html`<code>${item.detail}</code>`}</span>` : nothing}</span>
        ${on ? html`<span class="moves">
          <button type="button" class="moxi-button moxi-small move" data-action="up" aria-label="Move ${item.label} up"
            ?disabled=${!editable || !item.up}
            @click=${() => this.#show((show, drawn) => moveUp(show, item.name, drawn))}>↑</button>
          <button type="button" class="moxi-button moxi-small move" data-action="down" aria-label="Move ${item.label} down"
            ?disabled=${!editable || !item.down}
            @click=${() => this.#show((show, drawn) => moveDown(show, item.name, drawn))}>↓</button>
        </span>` : nothing}
      </li>`)}</ul>`;
  }

  #number(key: "dir.parts" | "context.warn_at" | "context.alert_at", value: number, editable: boolean, max: number) {
    return html`<div class="option" data-option=${key}>
      <span class="name"><span>${OPTION_LABELS[key]}</span>${this.#key(key)}</span>
      <input type="number" min="1" max=${max} step="1" .value=${live(String(value))} ?disabled=${!editable}
        aria-label=${OPTION_LABELS[key]}
        @change=${(event: Event) => {
          const input = event.target as HTMLInputElement;
          const number = Number(input.value);
          if (input.value.trim() === "" || !Number.isInteger(number)) {
            input.value = String(value);
            return;
          }
          this.#change(key, number);
        }}>
    </div>`;
  }

  #options(view: PageView) {
    const editable = view.editable && !(this.#sync?.busy ?? false);
    const v = view.values;
    return this.#section("options", "Options", nothing, html`
      <div class="option" data-option="separator">
        <span class="name"><span>${OPTION_LABELS.separator}</span>${this.#key("separator")}</span>
        <input type="text" .value=${live(v.separator)} ?disabled=${!editable} aria-label=${OPTION_LABELS.separator}
          @input=${(event: Event) => this.#change("separator", (event.target as HTMLInputElement).value)}>
      </div>
      <div class="option" data-option="color">
        <span class="name"><span>${OPTION_LABELS.color}</span>${this.#key("color")}</span>
        <button type="button" class="moxi-button moxi-small switch ${v.color ? "on" : ""}" role="switch"
          aria-checked=${v.color ? "true" : "false"} aria-label=${OPTION_LABELS.color} ?disabled=${!editable}
          @click=${() => this.#change("color", !v.color)}>${v.color ? "On" : "Off"}</button>
      </div>
      ${this.#number("dir.parts", v["dir.parts"], editable, 20)}
      ${this.#number("context.warn_at", v["context.warn_at"], editable, 100)}
      ${this.#number("context.alert_at", v["context.alert_at"], editable, 100)}`);
  }

  #claude(view: PageView, sync: Sync) {
    const c = view.claude;
    const off = c.held || sync.busy;
    return this.#section("claude", "Claude Code's status line", nothing, html`
      ${c.problem ? html`<moxi-ui-notice kind="failure" data-problem="claude" summary=${c.problem}></moxi-ui-notice>`
        : nothing}
      <p data-claude>${c.text}${c.command ? html` <code>${c.command}</code>` : nothing}</p>
      ${c.useShown || c.restoreShown ? html`<div class="acts">
        ${c.useShown ? html`<button type="button" class="moxi-button moxi-small" data-action="use" ?disabled=${off}
          @click=${() => void sync.act("use")}>Use Moxi's line</button>` : nothing}
        ${c.restoreShown ? html`<button type="button" class="moxi-button moxi-small" data-action="restore" ?disabled=${off}
          @click=${() => void sync.act("restore")}>Put my old line back</button>` : nothing}
        ${c.held ? html`<span class="dim" data-held>${HOLD}</span>` : nothing}
      </div>` : nothing}`, "claude");
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, StatuslinePage);
