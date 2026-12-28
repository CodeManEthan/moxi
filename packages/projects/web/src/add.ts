// <moxi-projects-add kind="...">: the add form, as `moxi projects add` takes it: the
// folder (an existing folder or a new one to create, hidden for a kind whose mint is
// `refuse`, with a hint when a contributed kind's module may supply the root), the name
// (filled from `/api/folder`'s checked `key` until someone types in it, then never again,
// and saying when `/api/folder` reports the key is taken), and `More settings` holding the
// kind (starting at `kind` when it is listed), the lead and, while notes is installed, the
// notes folder. While a contribution won't load, it says which: an add of a kind that
// module may declare is refused, and any other add goes ahead without it.
//
// It previews the links' questions for the current fields below More settings. A press
// while questions are still unseen shows and focuses them. The next press sends their
// answers with `/api/add`. The form shows the project, notes, warnings and unasked
// questions, or the refusal with its fix.
// When no answer comes back it can't know whether the add was made, so it says so, and
// that the directory may exist after a create. After every add that was made or may have
// been, it sends `CHANGED` on the document, so every projects component on the page reads
// its route again. On a done add it also sends `ADDED_EVENT`; when `cancelable` is set, a
// Cancel button sends `CANCEL_EVENT`.
//
// It reads `/api/kinds` when it connects and when its tab is shown again.
//
// `Browse`, beside the folder field, opens a panel inside the form (so inside the dialog
// that holds the form, never a second one) listing the folders under the roots the page
// server allows (`/api/browse`): the roots when there is more than one or one can't be
// listed, the path from the root down, and the folders of the folder shown, each opening
// it, with how many more there are past 200 and any line on what can't be read. `Use this
// folder` puts the folder shown in the folder field, as one that exists, and the name
// fills from it by the rule above. Escape or `Close` shuts the panel alone, and the focus
// goes back to `Browse`; every part of it is reached with the keyboard.

import { css, html, LitElement, nothing } from "lit";
import { live } from "lit/directives/live.js";
import { api, installed, readLater } from "/m/ui/client.js";

import { browseRoute, browseView, parseBrowse } from "./browse-model.ts";
import type { Browse } from "./browse-model.ts";

import { CHANGED, Feed, parseAdded, parseKinds, saidOf } from "./feed.ts";
import type { Kinds, Question } from "./feed.ts";
import {
  answerNow, FOLDER_WAIT_MS, folderRoute, parseAtPath, questionId, QuestionPreview, questionsRoute,
} from "./panel-model.ts";
import type { Asked } from "./panel-model.ts";
import { BASE } from "./styles.ts";
import {
  actedOf, addBody, addNameLine, addSaid, brokenLines, createLine, createShown, emptyForm, failureLine, folderFilled,
  folderHint, keyTyped, kindLabel, rootTyped, startKind,
} from "./views.ts";
import type { AddForm, AddSaid } from "./views.ts";

const TAG = "moxi-projects-add";

/** Sent (bubbling, composed) once an add succeeds. */
export const ADDED_EVENT = "moxi-projects-added";
/** Sent (bubbling, composed) when the form's Cancel button is pressed. */
export const CANCEL_EVENT = "moxi-projects-add-cancel";

const STYLES = [BASE, css`
  form { display: grid; gap: 14px; min-width: 0; padding: 16px 18px; border: 1px solid var(--moxi-border-strong);
         border-radius: var(--moxi-radius-lg); background: var(--moxi-bg); font-size: 14px; line-height: 1.45; }
  :host([bare]) form { padding: 0; border: 0; border-radius: 0; background: none; }
  h2 { margin: 0; font-size: 18px; font-weight: 600; }
  .fd { display: grid; gap: 6px; min-width: 0; }
  .lb { font-weight: 600; color: var(--moxi-text); }
  label.fld { display: grid; gap: 4px; min-width: 0; }
  label.fld > span { color: var(--moxi-text-dim); font-size: var(--moxi-font-size-sm); }
  .two { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
  @media (max-width: 520px) { .two { grid-template-columns: minmax(0, 1fr); } }
  label.rad { display: grid; grid-template-columns: 16px minmax(0, 1fr); gap: 2px 8px; align-content: start;
              padding: 10px 12px; border: 1px solid var(--moxi-border); border-radius: 8px;
              background: var(--moxi-bg-raised); cursor: pointer; min-width: 0; }
  label.rad.on { border-color: var(--moxi-accent); box-shadow: 0 0 0 1px var(--moxi-accent); }
  label.rad input { margin: 3px 0 0; accent-color: var(--moxi-accent); }
  label.rad b { font-weight: 600; }
  label.rad .sub { grid-column: 2; color: var(--moxi-text-dim); font-size: var(--moxi-font-size-sm);
                   overflow-wrap: anywhere; }
  input[type=text], select { width: 100%; min-height: 34px; padding: 6px 10px; }
  button.fold { display: flex; align-items: flex-start; gap: 10px; width: 100%; padding: 10px 0;
                border: 0; border-top: 1px solid var(--moxi-border); border-bottom: 1px solid var(--moxi-border);
                border-radius: 0; background: none; text-align: left; }
  button.fold:hover:not(:disabled) { background: none; }
  button.fold .chev { margin-top: 2px; color: var(--moxi-text-dim); transform: rotate(-90deg); }
  button.fold .chev.open { transform: none; }
  button.fold .ft { display: grid; gap: 2px; min-width: 0; }
  button.fold b { font-weight: 600; }
  .more { display: grid; gap: 10px; min-width: 0; }
  .bar { display: flex; flex-wrap: wrap; justify-content: flex-end; align-items: center; gap: 10px; }
  .bar button { min-height: 32px; padding: 4px 14px; font-weight: 600; }
  .bar button.go { color: var(--moxi-on-accent, var(--moxi-bg)); }
  .broken { padding-left: 8px; border-left: 3px solid var(--moxi-error); font-size: var(--moxi-font-size-sm); }
  .said { display: grid; gap: 2px; padding-left: 8px; border-left: 3px solid var(--moxi-border-strong); }
  .said.ok { border-left-color: var(--moxi-ok); color: var(--moxi-text); }
  .said.error { border-left-color: var(--moxi-error); color: var(--moxi-error); }
  .said.warn { border-left-color: var(--moxi-warn); color: var(--moxi-text); }
  .pick { display: flex; gap: 8px; min-width: 0; }
  .pick input { flex: 1 1 auto; min-width: 0; }
  .pick button { flex: none; min-height: 34px; padding: 4px 12px; }
  .browse { display: grid; gap: 8px; min-width: 0; padding: 10px 12px; border: 1px solid var(--moxi-border);
            border-radius: 8px; background: var(--moxi-bg-raised); }
  .browse .roots, .browse .crumbs { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 6px; min-width: 0; }
  .browse .roots button { padding: 2px 8px; font-size: var(--moxi-font-size-sm); overflow-wrap: anywhere; text-align: left; }
  .browse .roots button[aria-pressed="true"] { border-color: var(--moxi-selected); }
  .browse .crumbs button { padding: 0 4px; border: 0; background: none; color: var(--moxi-accent);
                           overflow-wrap: anywhere; text-align: left; }
  .browse .crumbs [aria-current] { font-weight: 600; overflow-wrap: anywhere; }
  .browse .crumbs .sep { color: var(--moxi-text-dim); }
  .browse ul { display: grid; gap: 2px; max-height: 240px; margin: 0; padding: 0; overflow-y: auto; list-style: none; }
  .browse li button { width: 100%; padding: 4px 8px; border-color: transparent; background: none; text-align: left;
                      overflow-wrap: anywhere; }
  .browse li button:hover:not(:disabled) { border-color: var(--moxi-border); }
  .browse p { margin: 0; }
`];

export class ProjectsAdd extends LitElement {
  static styles = STYLES;

  static properties = {
    cancelable: { type: Boolean },
    form: { state: true },
    moreOpen: { state: true },
    sending: { state: true },
    said: { state: true },
    browseOpen: { state: true },
    browse: { state: true },
    browseSaid: { state: true },
  };

  cancelable = false;
  form: AddForm = emptyForm("");
  moreOpen = false;
  sending = false;
  said: AddSaid | null = null;
  /** Whether the Browse panel is open, the answer it shows, and the line for a read of it
   * that was refused or failed. */
  browseOpen = false;
  browse: Browse | null = null;
  browseSaid: string | null = null;
  #browsing = 0;
  #wanted: string | null = null;
  #feed: Feed<Kinds> | null = null;
  #asked: Asked | null = null;
  #waiting: string | null = null;
  #cancelFolder = (): void => {};
  #preview = new QuestionPreview((route) => api("projects", route), readLater, () => this.requestUpdate());
  #reviewing = false;
  #connected = 0;
  #shown = (): void => {
    if (document.visibilityState === "visible") void this.#feed?.refresh();
  };

  connectedCallback(): void {
    super.connectedCallback();
    this.#connected += 1;
    this.#wanted = this.getAttribute("kind") || null;
    const feed = new Feed<Kinds>(() => api("projects", "api/kinds"), parseKinds, () => {
      if (this.form.kind === "" || !feed.value?.found.some((kind) => kind.name === this.form.kind)) {
        this.form = { ...this.form, kind: startKind(feed.value, this.#wanted) ?? "" };
      }
      this.requestUpdate();
    });
    this.#feed = feed;
    void feed.refresh();
    document.addEventListener("visibilitychange", this.#shown);
  }

  disconnectedCallback(): void {
    super.disconnectedCallback();
    this.#connected += 1;
    this.#browsing += 1;
    this.#cancelFolder();
    this.#preview.change(null);
    this.#feed?.close();
    this.#feed = null;
    document.removeEventListener("visibilitychange", this.#shown);
  }

  protected willUpdate(): void {
    this.#preview.change(this.#questionsRoute());
  }

  protected updated(): void {
    this.#preview.rendered();
  }

  #questionsRoute(): string | null {
    const { root, key, kind, lead, create } = this.form;
    const canCreate = createShown(this.#feed?.value ?? null, kind);
    return questionsRoute({ folder: root, name: key, kind, lead, create }, { canCreate });
  }

  #ready(): boolean {
    return (this.#feed?.value ?? null) !== null && (this.form.named === true || this.#waiting === null);
  }

  /** Focuses the folder input. */
  override focus(): void {
    this.renderRoot.querySelector<HTMLInputElement>('input[name="root"]')?.focus();
  }

  /** Reads `/api/folder` after the debounce wait so the server checks the key and says
   * whether it is taken. Stale answers for another value, or after the user typed a name,
   * never overwrite the name. */
  #readFolder(typed: string, waitMs = FOLDER_WAIT_MS): void {
    this.#cancelFolder();
    if (typed.trim() === "") {
      this.#waiting = null;
      this.#asked = null;
      return;
    }
    this.#waiting = typed;
    this.#cancelFolder = readLater(() => this.#askFolder(typed), waitMs);
  }

  async #askFolder(typed: string): Promise<void> {
    const mine = this.#connected;
    let answer;
    try {
      answer = await api("projects", folderRoute(typed));
    } catch {
      answer = { status: 0, data: null };
    }
    if (mine !== this.#connected || this.form.root !== typed) return;
    this.#waiting = null;
    const read = answer.status === 200 ? parseAtPath(answer.data) : null;
    if (read !== null) {
      this.#asked = { typed, answer: read };
      this.form = folderFilled(this.form, read);
    }
    this.requestUpdate();
  }

  render() {
    const feed = this.#feed;
    if (feed === null || feed.gone) return nothing;
    const kinds = feed.value;
    const form = this.form;
    const create = createShown(kinds, form.kind);
    const notes = installed("notes");
    const broken = brokenLines(kinds);
    const state = feed.loading ? "loading" : kinds === null ? "failed" : "up";
    const answer = answerNow(this.#asked, form.root);
    const nameLine = addNameLine(form, answer);
    const hint = folderHint(kinds, form.kind);
    return html`<form data-state=${state} @submit=${this.#submit} aria-busy=${this.sending ? "true" : "false"}>
      <h2>Add a project</h2>
      ${state === "loading" ? html`<div class="placeholder"></div>` : nothing}
      ${feed.failure !== null ? html`<p class="problem" data-line="failed">${failureLine(feed.failure)}</p>` : nothing}
      ${broken.map((line) => html`<p class="broken" data-line="broken">${line}</p>`)}
      <div class="fd">
        <label class="lb" for="add-root">Its folder</label>
        ${create ? html`<div class="two" role="radiogroup" aria-label="Folder choice" data-part="create">
          <label class=${form.create ? "rad" : "rad on"}>
            <input type="radio" name="mode" value="existing" .checked=${live(!form.create)}
              @change=${() => this.#setCreate(false)}>
            <b>One I already have</b>
            <span class="sub">Type its path.</span>
          </label>
          <label class=${form.create ? "rad on" : "rad"}>
            <input type="radio" name="mode" value="new" .checked=${live(form.create)}
              @change=${() => this.#setCreate(true)}>
            <b>A new folder</b>
            <span class="sub">${createLine(kinds, form.kind)}</span>
          </label>
        </div>` : nothing}
        <div class="pick">
          <input id="add-root" type="text" name="root" autocomplete="off" spellcheck="false"
            .value=${live(form.root)} @input=${this.#root}>
          <button type="button" data-action="browse" aria-expanded=${this.browseOpen ? "true" : "false"}
            aria-controls="add-browse" @click=${this.#toggleBrowse}>Browse</button>
        </div>
        ${this.browseOpen ? this.#browsePanel() : nothing}
        ${hint !== null ? html`<p class="dim" data-line="folder-hint">${hint}</p>` : nothing}
      </div>
      <div class="fd">
        <label class="lb" for="add-key">Name</label>
        <input id="add-key" type="text" name="key" required autocomplete="off" spellcheck="false"
          .value=${live(form.key)} @input=${this.#key}>
        ${nameLine !== "" ? html`<p class="dim" data-line="name">${nameLine}</p>` : nothing}
      </div>
      <button type="button" class="fold" data-action="more" aria-expanded=${this.moreOpen ? "true" : "false"}
        @click=${() => { this.moreOpen = !this.moreOpen; }}>
        <moxi-ui-icon name="chevron" class=${this.moreOpen ? "chev open" : "chev"}></moxi-ui-icon>
        <span class="ft">
          <b>More settings</b>
          <span class="dim">${notes ? "All optional: kind of project, lead agent, notes folder"
            : "All optional: kind of project, lead agent"}</span>
        </span>
      </button>
      ${this.moreOpen ? html`<div class="more" data-part="more">
        <label class="fld"><span>Kind</span>
          <select name="kind" .value=${live(form.kind)} @change=${this.#field("kind")} ?disabled=${kinds === null}>
            ${(kinds?.found ?? []).map((kind) => html`<option value=${kind.name} title=${kind.doc}
              ?selected=${kind.name === form.kind}>${kindLabel(kind)}</option>`)}
          </select></label>
        <label class="fld"><span>Lead agent (optional)</span>
          <input type="text" name="lead" autocomplete="off" spellcheck="false"
            .value=${live(form.lead)} @input=${this.#field("lead")}></label>
        ${notes ? html`<label class="fld"><span>Notes folder (optional)</span>
          <input type="text" name="notes_root" autocomplete="off" spellcheck="false"
            .value=${live(form.notesRoot)} @input=${this.#field("notesRoot")}></label>` : nothing}
      </div>` : nothing}
      ${this.#preview.fields.map((question) => this.#questionField(question))}
      <div class="bar">
        ${this.cancelable ? html`<button type="button" data-action="cancel" ?disabled=${this.sending}
          @click=${this.#cancel}>Cancel</button>` : nothing}
        <button type="submit" class="go" ?disabled=${this.sending || !this.#ready()}>Add project</button>
      </div>
      ${this.said ? html`<div class="said ${this.said.tone}" data-line="said" data-tone=${this.said.tone}
        role="status">${this.said.lines.map((line) => html`<p>${line}</p>`)}</div>` : nothing}
      ${this.said?.warnings?.length ? html`<div class="said warn" data-line="warning" role="status">
        ${this.said.warnings.map((line) => html`<p>${line}</p>`)}</div>` : nothing}
    </form>`;
  }

  #questionField(question: Question) {
    const id = questionId(question);
    const value = this.#preview.answer(question);
    const pick = (event: Event): void => {
      this.#preview.pick(id, (event.target as HTMLInputElement | HTMLSelectElement).value);
      this.requestUpdate();
    };
    return html`<label class="fld"><span>${question.text}</span>${question.choices.length
      ? html`<select data-question=${id} name=${id} ?disabled=${this.sending} .value=${live(value)} @change=${pick}>
          ${value === "" ? html`<option value="" selected></option>` : nothing}
          ${question.choices.map((choice) => html`<option value=${choice}
            ?selected=${choice === value}>${choice}</option>`)}
        </select>`
      : html`<input data-question=${id} name=${id} type="text" autocomplete="off" spellcheck="false"
          ?disabled=${this.sending} .value=${live(value)} @input=${pick}>`}</label>`;
  }

  #browsePanel() {
    const view = this.browse === null ? null : browseView(this.browse);
    const crumbs = view?.crumbs ?? [];
    const last = crumbs.length - 1;
    return html`<div class="browse" id="add-browse" role="group" aria-label="Browse folders" data-part="browse"
      data-state=${view === null ? (this.browseSaid === null ? "loading" : "failed") : "up"}
      @keydown=${this.#browseKeys}>
      ${view === null && this.browseSaid === null ? html`<p class="dim" data-line="reading">Reading…</p>` : nothing}
      ${view !== null && view.roots.length ? html`<div class="roots" data-part="roots" role="group" aria-label="Folders Browse lists">
        ${view.roots.map((root) => html`<button type="button" data-root=${root.path}
          aria-pressed=${root.current ? "true" : "false"} @click=${() => this.#list(root.path)}>${root.path}${
          root.words !== "" ? html` <span class="dim">${root.words}</span>` : nothing}</button>`)}
      </div>` : nothing}
      ${crumbs.length ? html`<nav class="crumbs" aria-label="Folder path" data-part="crumbs">
        ${crumbs.map((crumb, i) => i === last ? html`<span aria-current="location">${crumb.name}</span>`
          : html`<button type="button" data-path=${crumb.path} @click=${() => this.#list(crumb.path)}>${crumb.name}</button>
            <span class="sep" aria-hidden="true">›</span>`)}
      </nav>` : nothing}
      ${view !== null && view.folders.length ? html`<ul aria-label="Folders" data-part="folders">
        ${view.folders.map((folder) => html`<li><button type="button" data-folder=${folder.path}
          @click=${() => this.#list(folder.path)}>${folder.name}</button></li>`)}
      </ul>` : nothing}
      ${view !== null && view.listLine !== "" ? html`<p class="dim" data-line="list">${view.listLine}</p>` : nothing}
      ${view?.problem ? html`<p class="problem" data-line="problem" role="status">${view.problem}</p>` : nothing}
      ${this.browseSaid !== null ? html`<p class="problem" data-line="refused" role="status">${this.browseSaid}</p>` : nothing}
      ${view?.note ? html`<p class="dim" data-line="note">${view.note}</p>` : nothing}
      <div class="bar">
        <button type="button" data-action="browse-close" @click=${() => this.#closeBrowse()}>Close</button>
        ${view?.pick ? html`<button type="button" class="go" data-action="use"
          @click=${(event: Event) => this.#use(event, view.pick as string)}>Use this folder</button>` : nothing}
      </div>
    </div>`;
  }

  #toggleBrowse = (): void => {
    if (this.browseOpen) {
      this.#closeBrowse();
      return;
    }
    this.browseOpen = true;
    this.browse = null;
    this.browseSaid = null;
    void this.#list(null);
  };

  /** Lists `path` (Browse's first root when null), then puts the focus on its first
   * folder, else on the panel's first button. A refused or failed read keeps the
   * folder shown and says why. */
  async #list(path: string | null): Promise<void> {
    const mine = ++this.#browsing;
    let answer;
    try {
      answer = await api("projects", browseRoute(path));
    } catch {
      answer = { status: 0, data: null };
    }
    if (mine !== this.#browsing || !this.browseOpen) return;
    const read = answer.status === 200 ? parseBrowse(answer.data) : null;
    if (read !== null) {
      this.browse = read;
      this.browseSaid = null;
    } else {
      this.browseSaid = answer.status >= 400 && answer.status < 500
        ? (saidOf(answer.data) ?? `projects' page server refused it (${answer.status})`)
        : "Browse couldn't read the folders right now.";
    }
    await this.updateComplete;
    const panel = this.renderRoot.querySelector<HTMLElement>('[data-part="browse"]');
    const first = panel?.querySelector<HTMLElement>('[data-part="folders"] button')
      ?? panel?.querySelector<HTMLElement>('[data-action="use"]')
      ?? panel?.querySelector<HTMLElement>("button");
    first?.focus();
  }

  #closeBrowse(): void {
    this.#browsing += 1;
    this.browseOpen = false;
    void this.updateComplete.then(() => {
      this.renderRoot.querySelector<HTMLElement>('[data-action="browse"]')?.focus();
    });
  }

  #use(event: Event, path: string): void {
    event.preventDefault();
    this.form = { ...rootTyped(this.form, path), create: false };
    this.#readFolder(path, 0);
    this.#closeBrowse();
  }

  #browseKeys = (event: KeyboardEvent): void => {
    if (event.key !== "Escape") return;
    event.preventDefault();
    event.stopPropagation();
    this.#closeBrowse();
  };

  #root = (event: Event): void => {
    const typed = (event.target as HTMLInputElement).value;
    this.form = rootTyped(this.form, typed);
    this.#readFolder(typed, FOLDER_WAIT_MS);
  };

  #key = (event: Event): void => {
    this.form = keyTyped(this.form, (event.target as HTMLInputElement).value);
  };

  #field(name: "kind" | "lead" | "notesRoot") {
    return (event: Event): void => {
      const value = (event.target as HTMLInputElement | HTMLSelectElement).value;
      this.form = { ...this.form, [name]: value };
    };
  }

  #setCreate(create: boolean): void {
    this.form = { ...this.form, create };
  }

  #cancel = (): void => {
    this.dispatchEvent(new Event(CANCEL_EVENT, { bubbles: true, composed: true }));
  };

  #submit = async (event: Event): Promise<void> => {
    event.preventDefault();
    if (this.sending || this.#reviewing || !this.#ready()) return;
    const route = this.#questionsRoute();
    this.#reviewing = true;
    let press;
    try {
      press = await this.#preview.press(route);
      if (press.action === "show") {
        await this.updateComplete;
        if (this.isConnected && route === this.#questionsRoute()) {
          this.renderRoot.querySelector<HTMLElement>("[data-question]")?.focus();
        }
      }
    } finally {
      this.#reviewing = false;
    }
    if (press.action !== "send" || !this.isConnected || route !== this.#questionsRoute() || !this.#ready()) return;
    const kinds = this.#feed?.value ?? null;
    const body = addBody(this.form, { kinds, notes: installed("notes") });
    const created = body.create === true;
    this.sending = true;
    this.said = null;
    try {
      const answer = await api("projects", "api/add",
        press.answers.length > 0 ? { ...body, answers: press.answers } : body);
      const acted = actedOf(answer.status, answer.data, parseAdded);
      this.said = addSaid(acted, created);
      if (acted.outcome === "done") {
        this.#cancelFolder();
        this.#waiting = null;
        this.#asked = null;
        this.#preview.change(null);
        this.form = emptyForm(this.form.kind);
        this.moreOpen = false;
        this.dispatchEvent(new CustomEvent(ADDED_EVENT, {
          bubbles: true,
          composed: true,
          detail: {
            project: acted.value.project,
            hasNotices: acted.value.warnings.length > 0 || acted.value.asked.length > 0,
          },
        }));
      }
      if (acted.outcome !== "refused") document.dispatchEvent(new Event(CHANGED));
    } finally {
      this.sending = false;
    }
  };
}

if (!customElements.get(TAG)) customElements.define(TAG, ProjectsAdd);
