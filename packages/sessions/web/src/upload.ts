// <moxi-sessions-upload>: the list's Upload panel, drawn at the desk only (its routes are
// not the gateway's). It names the formats installed (`/api/uploads/formats`), and takes
// files or a folder by a drop on its area or by its two pickers (several files, or a
// folder).
//
// One drop or pick is one run: the panel opens a run (`/api/uploads/open`), sends each
// file to `/api/uploads/file` with its position `n` from 1 and its name (its path in the
// folder dropped or picked, else its name), showing each file's bytes sent, then starts
// the run (`/api/uploads/start`). sessions reads the run's files as one set, so a
// transcript's subagent files are read with it. While the run is open, queued or running
// the panel reads `/api/uploads/runs` every 2 s; when it is done it fires `uploaded`, and
// the list reads again. The panel holds the names it sent; a run it didn't send (the page
// reloaded mid-run) is shown by position, `file 3`. Its words come from `upload-model.ts`.

import { css, html, LitElement, nothing } from "lit";
import { api, upload } from "/m/ui/client.js";

import {
  ACCEPT, CLOSE, DROP_HERE, fileLines, FORMATS, nameOf, NOTHING_SENT, OPEN_FAILED, parseFormats, parseRuns,
  PICK_FILES, PICK_FOLDER, POLL_MS, runLine, shownRun, unfinished,
} from "./upload-model.ts";
import type { Formats, Run, Sent } from "./upload-model.ts";

const TAG = "moxi-sessions-upload";
const MODULE = "sessions";

interface Picked {
  file: File;
  name: string;
}

/** Every file under a dropped entry, each with its path in what was dropped. */
async function entryFiles(entry: any): Promise<Picked[]> {
  if (entry === null) return [];
  if (entry.isFile) {
    const file: File = await new Promise((resolve, reject) => entry.file(resolve, reject));
    return [{ file, name: nameOf(file, entry.fullPath) }];
  }
  if (!entry.isDirectory) return [];
  const reader = entry.createReader();
  const found: Picked[] = [];
  for (;;) {
    const batch: any[] = await new Promise((resolve, reject) => reader.readEntries(resolve, reject));
    if (!batch.length) break;
    for (const child of batch) found.push(...await entryFiles(child));
  }
  return found;
}

export class SessionsUpload extends LitElement {
  static styles = css`
    :host { display: block; margin: 8px 0 12px; padding: 12px; border: 1px solid var(--moxi-border);
            border-radius: var(--moxi-radius); }
    .top { display: flex; justify-content: space-between; align-items: baseline; gap: 12px; }
    .fmts { color: var(--moxi-text-dim); }
    .drop { margin: 10px 0; padding: 18px; border: 1px dashed var(--moxi-border-strong); border-radius: var(--moxi-radius);
            text-align: center; color: var(--moxi-text-dim); }
    .drop[data-over] { border-style: solid; color: var(--moxi-text); }
    .picks { display: flex; gap: 14px; justify-content: center; margin-top: 8px; }
    label.pick { cursor: pointer; color: var(--moxi-text); text-decoration: underline; }
    label.pick input { display: none; }
    button { font: inherit; background: none; border: none; padding: 0; cursor: pointer; color: var(--moxi-text); }
    ol { margin: 6px 0 0; padding-left: 0; list-style: none; }
    li { display: flex; gap: 10px; justify-content: space-between; font-variant-numeric: tabular-nums; }
    li .name { overflow-wrap: anywhere; min-width: 0; }
    li .d { color: var(--moxi-text-dim); white-space: nowrap; }
    .run { margin-top: 8px; }
  `;

  #formats: Formats | null = null;
  #runs: Run[] = [];
  /** The run this panel started, the names it sent and how far each got. */
  #own: string | null = null;
  #names: string[] | null = null;
  #sent: Sent[] | null = null;
  #line: string | null = null;
  #over = false;
  #busy = false;
  #timer: ReturnType<typeof setTimeout> | null = null;
  #told: string | null = null;

  connectedCallback(): void {
    super.connectedCallback();
    void this.#readFormats();
    void this.#readRuns();
  }

  disconnectedCallback(): void {
    super.disconnectedCallback();
    if (this.#timer !== null) clearTimeout(this.#timer);
    this.#timer = null;
  }

  async #readFormats(): Promise<void> {
    const answer = await api(MODULE, "api/uploads/formats");
    this.#formats = answer.status === 200 ? parseFormats(answer.data) : null;
    this.requestUpdate();
  }

  async #readRuns(): Promise<void> {
    if (this.#timer !== null) clearTimeout(this.#timer);
    this.#timer = null;
    const answer = await api(MODULE, "api/uploads/runs");
    const runs = answer.status === 200 ? parseRuns(answer.data) : null;
    if (runs !== null) this.#runs = runs;
    const run = shownRun(this.#runs, this.#own);
    if (run !== null && run.state === "done" && this.#told !== run.run) {
      this.#told = run.run;
      this.dispatchEvent(new CustomEvent("uploaded", { bubbles: true, composed: true }));
    }
    if (this.isConnected && (this.#busy || unfinished(run?.state))) {
      this.#timer = setTimeout(() => void this.#readRuns(), POLL_MS);
    }
    this.requestUpdate();
  }

  /** One drop or pick: open a run, send each file, start it. */
  async #send(picked: Picked[]): Promise<void> {
    if (!picked.length || this.#busy) return;
    this.#busy = true;
    this.#line = null;
    this.#names = picked.map((item) => item.name);
    this.#sent = picked.map((item) => ({ sent: 0, total: item.file.size, refused: null }));
    this.#own = null;
    this.requestUpdate();
    try {
      const opened = await api(MODULE, "api/uploads/open", {});
      const run = opened.status === 200 && typeof opened.data?.run === "string" ? opened.data.run as string : null;
      if (run === null) {
        this.#line = opened.data?.refused ? `${OPEN_FAILED}: ${opened.data.refused}` : `${OPEN_FAILED}.`;
        return;
      }
      this.#own = run;
      let taken = 0;
      for (const [at, item] of picked.entries()) {
        const query = new URLSearchParams({ run, n: String(at + 1), name: item.name });
        const answer = await upload(MODULE, `api/uploads/file?${query}`, item.file, (sent) => {
          this.#sent![at] = { ...this.#sent![at], sent };
          this.requestUpdate();
        });
        if (answer.status === 200) {
          taken++;
          this.#sent![at] = { ...this.#sent![at], sent: item.file.size };
        } else {
          const why = answer.data?.refused ?? answer.data?.error ?? (answer.status ? `status ${answer.status}` : "no answer");
          this.#sent![at] = { ...this.#sent![at], refused: String(why) };
        }
        this.requestUpdate();
      }
      if (!taken) {
        this.#line = NOTHING_SENT;
        return;
      }
      const started = await api(MODULE, "api/uploads/start", { run });
      if (started.status !== 200) {
        this.#line = started.data?.refused ? `${OPEN_FAILED}: ${started.data.refused}` : `${OPEN_FAILED}.`;
      }
    } finally {
      this.#busy = false;
      void this.#readRuns();
    }
  }

  async #dropped(event: DragEvent): Promise<void> {
    event.preventDefault();
    this.#over = false;
    const items = [...(event.dataTransfer?.items ?? [])].filter((item) => item.kind === "file");
    const entries = items.map((item) => (item as any).webkitGetAsEntry?.() ?? null);
    let picked: Picked[];
    if (entries.length && entries.every((entry) => entry !== null)) {
      picked = (await Promise.all(entries.map(entryFiles))).flat();
    } else {
      picked = [...(event.dataTransfer?.files ?? [])].map((file) => ({ file, name: nameOf(file) }));
    }
    await this.#send(picked);
  }

  #picked(event: Event): void {
    const input = event.target as HTMLInputElement;
    const picked = [...(input.files ?? [])].map((file) => ({ file, name: nameOf(file) }));
    input.value = "";
    void this.#send(picked);
  }

  render() {
    const run = shownRun(this.#runs, this.#own);
    // The names and bytes sent are this panel's own run's; another run's files are by position.
    const mine = run === null || run.run === this.#own;
    const lines = fileLines(mine ? this.#names : null, mine ? this.#sent : null, run);
    return html`
      <div class="top">
        <span class="fmts" data-line="formats">${this.#formats !== null ? html`${FORMATS}: ${
          this.#formats.formats.map((f) => f.name).join(", ")}` : nothing}</span>
        <button type="button" data-action="close" @click=${() => this.dispatchEvent(new CustomEvent("close"))}>${
          CLOSE}</button>
      </div>
      <div class="drop" data-part="drop" ?data-over=${this.#over}
        @dragover=${(event: DragEvent) => {
          event.preventDefault();
          if (!this.#over) { this.#over = true; this.requestUpdate(); }
        }}
        @dragleave=${() => { this.#over = false; this.requestUpdate(); }}
        @drop=${(event: DragEvent) => void this.#dropped(event)}>
        ${DROP_HERE}
        <div class="picks">
          <label class="pick">${PICK_FILES}<input type="file" multiple accept=${ACCEPT} data-pick="files"
            ?disabled=${this.#busy} @change=${(event: Event) => this.#picked(event)}></label>
          <label class="pick">${PICK_FOLDER}<input type="file" multiple webkitdirectory data-pick="folder"
            ?disabled=${this.#busy} @change=${(event: Event) => this.#picked(event)}></label>
        </div>
      </div>
      ${this.#line !== null ? html`<p class="run" data-line="said" role="status">${this.#line}</p>` : nothing}
      ${run !== null ? html`<p class="run" data-line="run" data-state=${run.state} role="status">${runLine(run)}</p>`
        : nothing}
      ${lines.length ? html`<ol data-part="files">${lines.map((line) => html`<li data-n=${line.n}><span class="name">${
        line.name}</span><span class="d">${line.detail}</span></li>`)}</ol>` : nothing}
    `;
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, SessionsUpload);
