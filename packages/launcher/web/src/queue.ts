// <moxi-launcher-queue>: the run queue, a block on the Modules page.
// It reads `/api/queue` and follows the `queue` topic, showing rotation entries in rotation
// order, each with the setup its runs start from and Edit to that setup's side sheet on Home
// (Home lists no setup a lane uses, as the line under Rotation says), then running jobs, waiting jobs in the exact order `queue list` gives them (never
// sorted here), and the last ended jobs. Clicking any job opens its settings, brief, runs,
// hand-offs and events from `/api/queue-job`.
//
// On the Modules page ui places usage's `limits` card beside it in the grid. A host that
// sets `open` on it anywhere else gets usage's own `limits` block placed beside the queue
// through `place()`, the column staying full width when usage is not installed. No Moxi
// host sets `open` on it.

import { css, html, LitElement, nothing } from "lit";
import type { PropertyValues } from "lit";
import { repeat } from "lit/directives/repeat.js";
import { api, gateway, installed, navigate, place, subscribe, times } from "./client.ts";

import { Feed, parseQueue } from "./feed.ts";
import type { QueueEntry, QueueJob, QueueJobs } from "./feed.ts";
import {
  countsText, EDIT_SETUP, entryRoomText, groupJobs, jobKindText, LANES_UNLISTED, laneSetup, NO_SETUP,
  parseQueueAct, parseQueueDetail, parseQueueTick, placeHref, positionText, runBoundText, sessionLink,
  SETUP_WORD, shortStamp, wallClockText,
} from "./queue-model.ts";
import type { QueueCounts, QueueJobDetail, QueuePlace, QueueRun } from "./queue-model.ts";

const TAG = "moxi-launcher-queue";

function onModulesView(): boolean {
  const path = location.pathname.replace(/\/+$/, "");
  return path === "/m/ui/modules";
}

interface DetailState {
  seq: number;
  loading: boolean;
  item: QueueJobDetail | null;
  error: string | null;
}

export class LauncherQueue extends LitElement {
  static styles = css`
    :host { display: block; min-width: 0; font-size: 14px; color: var(--moxi-text); }
    * { box-sizing: border-box; }
    .layout { display: grid; gap: 16px; grid-template-columns: minmax(0, 1fr); min-width: 0; }
    .layout.with-limits { grid-template-columns: minmax(0, 1fr) minmax(16rem, 22rem); align-items: start; }
    .main, .limits, .group { min-width: 0; }
    .limits { padding: 10px 12px; border: 1px solid var(--moxi-border);
              border-radius: var(--moxi-radius-lg, 8px); background: var(--moxi-bg-raised); }
    .limits[hidden] { display: none; }
    .head { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between;
            gap: 8px 12px; padding-left: 8px; border-left: 3px solid var(--moxi-accent); }
    h2 { margin: 0; font-size: 15px; font-weight: 600; }
    h3 { margin: 14px 0 6px; font-size: 12px; font-weight: 600; letter-spacing: 0.03em;
         text-transform: uppercase; color: var(--moxi-text-dim); }
    .count, .dim { color: var(--moxi-text-dim); }
    .count { margin-left: 8px; font-weight: 400; font-size: 13px; }
    h3 .count { letter-spacing: normal; text-transform: none; overflow-wrap: anywhere; }
    .meta [data-field="count"] { min-width: 0; overflow-wrap: anywhere; }
    p { margin: 4px 0 0; overflow-wrap: anywhere; }
    a { color: var(--moxi-accent); text-decoration: none; overflow-wrap: anywhere; }
    a:hover { text-decoration: underline; }
    :focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: 2px; }
    ul { display: grid; gap: 0; margin: 4px 0 0; padding: 0; list-style: none; min-width: 0; }
    li { display: grid; gap: 3px; min-width: 0; padding: 8px 2px; border-top: 1px solid var(--moxi-border); }
    .entry-top, .meta { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 10px; min-width: 0; }
    .entry-name, .name { font-weight: 600; min-width: 0; overflow-wrap: anywhere; }
    .kind { flex: 1 1 8em; min-width: 0; overflow-wrap: anywhere; color: var(--moxi-text-dim); }
    .state { flex: none; color: var(--moxi-text-dim); font-size: 13px; }
    .toggle { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 8px; width: 100%;
              padding: 0; border: 0; background: none; color: inherit; font: inherit;
              text-align: left; cursor: pointer; min-width: 0; }
    .toggle:hover .name { text-decoration: underline; }
    .acts { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin-top: 2px; min-width: 0; }
    button.act { padding: 2px 9px; border: 1px solid var(--moxi-border-strong, var(--moxi-border));
                 border-radius: var(--moxi-radius, 4px); background: var(--moxi-bg, transparent);
                 color: var(--moxi-text); font: inherit; font-size: 12px; line-height: 1.5;
                 cursor: pointer; }
    button.act:hover:not(:disabled) { background: var(--moxi-bg-hover, var(--moxi-bg-sunken)); }
    button.act:disabled { opacity: 0.6; cursor: progress; }
    .badge { display: inline-block; padding: 0 6px; border-radius: var(--moxi-radius, 4px);
             font-size: 12px; line-height: 1.5; background: var(--moxi-bg-sunken);
             color: var(--moxi-text-dim); }
    .badge.first { color: var(--moxi-accent); font-weight: 600; }
    .badge.out { color: var(--moxi-text-dim); }
    li[data-state="failed"] .state, .problem { color: var(--moxi-error); }
    .warn { color: var(--moxi-warn, var(--moxi-text-dim)); }
    .small { font-size: 12px; }
    code { font-family: var(--moxi-font-mono); font-size: 12px; overflow-wrap: anywhere; }
    .folder { color: var(--moxi-text-dim); }
    .notice { color: var(--moxi-text-dim); }
    .notice[data-resolved="false"] { color: var(--moxi-error); }
    .detail { margin-top: 6px; padding: 8px 10px; border: 1px solid var(--moxi-border);
              border-radius: var(--moxi-radius, 4px); background: var(--moxi-bg-sunken);
              display: grid; gap: 8px; min-width: 0; font-size: 13px; }
    .detail h4 { margin: 0 0 3px; font-size: 12px; font-weight: 600; color: var(--moxi-text-dim);
                 text-transform: uppercase; letter-spacing: 0.03em; }
    .kv { display: grid; gap: 2px; margin: 0; }
    .kv-row { display: flex; flex-wrap: wrap; gap: 2px 8px; min-width: 0; }
    .kv-k { color: var(--moxi-text-dim); flex: none; }
    .kv-v { min-width: 0; overflow-wrap: anywhere; }
    pre.brief { margin: 0; padding: 6px 8px; border-radius: var(--moxi-radius, 4px);
                background: var(--moxi-bg-raised); font-family: var(--moxi-font-mono);
                font-size: 12px; white-space: pre-wrap; overflow-wrap: anywhere;
                max-height: 18em; overflow-y: auto; }
    .sublist { display: grid; gap: 6px; margin: 0; padding: 0; list-style: none; min-width: 0; }
    .sublist li { padding: 4px 0 0; border-top: 1px solid var(--moxi-border); }
    .sublist li:first-child { padding-top: 0; border-top: 0; }
    @media (max-width: 720px) {
      .layout.with-limits { grid-template-columns: minmax(0, 1fr); }
    }
  `;

  static properties = {
    open: { type: Boolean, reflect: true },
    hasLimits: { state: true },
    openSeq: { state: true },
    detail: { state: true },
    tickBusy: { state: true },
    tickNote: { state: true },
    tickError: { state: true },
    busySeq: { state: true },
    actErrors: { state: true },
  };

  open = false;
  hasLimits = false;
  openSeq: number | null = null;
  detail: DetailState | null = null;
  tickBusy = false;
  tickNote: string | null = null;
  tickError = false;
  busySeq: number | null = null;
  actErrors = new Map<number, string>();

  #feed: Feed<QueueJobs> | null = null;
  #stop: (() => void) | null = null;
  #limitsPlaced = false;
  #limitsRun = 0;
  #detailGen = 0;

  #shown = (): void => {
    if (document.visibilityState === "visible") void this.#feed?.refresh();
  };

  connectedCallback(): void {
    super.connectedCallback();
    if (gateway()) return;
    const feed = new Feed<QueueJobs>(() => api("launcher", "api/queue"), parseQueue, () => {
      this.requestUpdate();
      this.#refreshOpenDetail();
    });
    this.#feed = feed;
    void feed.refresh().then(() => {
      if (this.#feed === feed) this.#stop = subscribe("launcher", "queue", (data) => feed.topic(data));
    });
    document.addEventListener("visibilitychange", this.#shown);
  }

  disconnectedCallback(): void {
    super.disconnectedCallback();
    this.#feed?.close();
    this.#feed = null;
    this.#stop?.();
    this.#stop = null;
    this.#limitsRun += 1;
    this.#limitsPlaced = false;
    this.hasLimits = false;
    const host = this.renderRoot.querySelector(".limits-host");
    if (host) host.replaceChildren();
    document.removeEventListener("visibilitychange", this.#shown);
  }

  protected updated(changed: PropertyValues<this>): void {
    super.updated(changed);
    if (gateway()) return;
    if (this.open && !onModulesView() && !this.#limitsPlaced) {
      void this.#placeLimits();
    } else if ((!this.open || onModulesView()) && this.#limitsPlaced) {
      this.#limitsRun += 1;
      this.#limitsPlaced = false;
      this.hasLimits = false;
      const host = this.renderRoot.querySelector(".limits-host");
      if (host) host.replaceChildren();
    }
  }

  async #placeLimits(): Promise<void> {
    const host = this.renderRoot.querySelector(".limits-host");
    if (host === null) return;
    this.#limitsPlaced = true;
    const run = (this.#limitsRun += 1);
    host.replaceChildren();
    let placed: Element | null = null;
    try {
      placed = await place(host, "usage", "limits");
    } catch {
      placed = null;
    }
    if (run !== this.#limitsRun || !this.isConnected) {
      placed?.remove();
      return;
    }
    this.hasLimits = placed !== null;
  }

  #refreshOpenDetail(): void {
    if (this.openSeq === null) return;
    const jobs = this.#feed?.value?.state === "up" ? this.#feed.value.jobs : [];
    const current = jobs.find((job) => job.seq === this.openSeq);
    if (current !== undefined) {
      void this.#loadDetail(current, { silent: true });
    }
  }

  #toggleJob(job: QueueJob): void {
    if (this.openSeq === job.seq) {
      this.openSeq = null;
      this.detail = null;
      this.#detailGen += 1;
      return;
    }
    this.openSeq = job.seq;
    void this.#loadDetail(job, { silent: false });
  }

  async #loadDetail(job: QueueJob, { silent }: { silent: boolean }): Promise<void> {
    const gen = (this.#detailGen += 1);
    if (!silent || this.detail?.seq !== job.seq) {
      this.detail = { seq: job.seq, loading: true, item: null, error: null };
    }
    const query = `api/queue-job?job_id=${encodeURIComponent(job.job_id)}&seq=${encodeURIComponent(String(job.seq))}`;
    const answer = await api("launcher", query);
    if (gen !== this.#detailGen || !this.isConnected || this.openSeq !== job.seq) return;
    const parsed = answer.status === 200 ? parseQueueDetail(answer.data) : null;
    if (parsed === null) {
      this.detail = { seq: job.seq, loading: false, item: null,
                      error: `Could not read job details (${answer.status || "no answer"}).` };
    } else if (parsed.state === "error") {
      this.detail = { seq: job.seq, loading: false, item: null,
                      error: parsed.detail ?? "Reading the queued job failed." };
    } else if (parsed.refused !== null) {
      this.detail = { seq: job.seq, loading: false, item: null,
                      error: parsed.refused.problem };
    } else {
      this.detail = { seq: job.seq, loading: false, item: parsed.item, error: null };
    }
  }

  #go(event: MouseEvent, target: QueuePlace): void {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    if (target.route.startsWith("#")) {
      navigate(target.module, "");
      location.hash = target.route;
    } else {
      navigate(target.module, target.route);
    }
  }

  async #tick(): Promise<void> {
    if (this.tickBusy) return;
    this.tickBusy = true;
    this.tickNote = null;
    this.tickError = false;
    const answer = await api("launcher", "api/queue-tick", {});
    if (!this.isConnected) return;
    this.tickBusy = false;
    const parsed = answer.status === 200 ? parseQueueTick(answer.data) : null;
    if (parsed === null) {
      this.tickError = true;
      this.tickNote = `Tick failed (${answer.status || "no answer"}).`;
    } else if (parsed.refused !== null) {
      this.tickError = true;
      this.tickNote = parsed.refused.problem;
    } else {
      this.tickError = false;
      this.tickNote = parsed.lines.join(" · ") || "ticked";
      void this.#feed?.refresh();
    }
  }

  async #act(job: QueueJob, kind: "hold" | "release" | "remove"): Promise<void> {
    if (this.busySeq === job.seq) return;
    this.busySeq = job.seq;
    const cleared = new Map(this.actErrors);
    cleared.delete(job.seq);
    this.actErrors = cleared;
    const answer = await api("launcher", `api/queue-${kind}`, { job_id: job.job_id });
    if (!this.isConnected) return;
    this.busySeq = null;
    const parsed = answer.status === 200 ? parseQueueAct(answer.data) : null;
    if (parsed === null) {
      this.actErrors = new Map(this.actErrors).set(
        job.seq, `Could not ${kind} ${job.job_id} (${answer.status || "no answer"}).`,
      );
      return;
    }
    if (parsed.refused !== null) {
      this.actErrors = new Map(this.actErrors).set(job.seq, parsed.refused.problem);
      return;
    }
    void this.#feed?.refresh();
  }

  render() {
    if (gateway()) return nothing;
    const feed = this.#feed;
    const value = feed?.value ?? null;
    const grouped = value?.state === "up"
      ? groupJobs(value.jobs)
      : { running: [] as QueueJob[], waiting: [] as QueueJob[], ended: [] as QueueJob[] };
    const liveCount = grouped.running.length + grouped.waiting.length;
    const entries = value?.state === "up" ? value.entries : [];
    const walked = value?.state === "up" ? value.walked : 0;

    let status: unknown = nothing;
    if (feed === null || (feed.loading && value === null)) {
      status = html`<p class="dim">Reading the queue…</p>`;
    } else if (feed.failure !== null) {
      status = html`<p class="problem">The queue could not be read: ${feed.failure.why}.</p>`;
    } else if (value?.state === "error") {
      status = html`<p class="problem">The queue could not be read: ${value.detail}</p>`;
    }

    const showBody = value?.state === "up";
    return html`<div class="layout ${this.hasLimits ? "with-limits" : ""}">
      <div class="main">
        <div class="head">
          <h2>Queue <span class="count">${liveCount} waiting or running</span></h2>
          <button type="button" class="act" data-act="tick" ?disabled=${this.tickBusy}
              @click=${() => void this.#tick()}>${this.tickBusy ? "Ticking…" : "Tick now"}</button>
        </div>
        ${this.tickNote ? html`<p class="${this.tickError ? "problem" : "dim"} small" data-line="tick-result">${this.tickNote}</p>` : nothing}
        ${status}
        ${showBody ? html`
          ${this.#entriesPart(entries, value.presets_error)}
          ${this.#runningPart(grouped.running, value.counts)}
          ${this.#waitingPart(grouped.waiting, walked)}
          ${this.#endedPart(grouped.ended)}
        ` : nothing}
      </div>
      <aside class="limits" data-part="limits" ?hidden=${!this.hasLimits}>
        <div class="limits-host"></div>
      </aside>
    </div>`;
  }

  #entriesPart(entries: QueueEntry[], presetsError: string | null) {
    return html`<section class="group" data-section="entries">
      <h3>Rotation</h3>
      <p class="dim small" data-line="lanes-unlisted">${LANES_UNLISTED}</p>
      ${presetsError ? html`<p class="problem" data-line="presets-error">presets.toml can't be read: ${presetsError}</p>` : nothing}
      ${entries.length === 0
        ? html`<p class="dim small" data-line="no-entries">No rotation entries configured.</p>`
        : html`<ul class="entries">${repeat(entries, (entry) => entry.name, (entry) => this.#entryRow(entry))}</ul>`}
    </section>`;
  }

  #entryRow(entry: QueueEntry) {
    return html`<li data-entry=${entry.name} data-harness=${entry.harness}
        data-in-rotation=${String(entry.in_rotation)}>
      <div class="entry-top">
        <span class="entry-name">${entry.name}</span>
        <span class="dim">${entry.harness}</span>
        <span class="badge ${entry.in_rotation ? "" : "out"}" data-field="rotation">${entry.in_rotation ? "in rotation" : "out of rotation"}</span>
        <span class="dim" data-field="running">running ${entry.running} of ${entry.max_running}</span>
        <span class="dim small" data-field="wall-clock">wall clock ${wallClockText(entry.wall_clock_s)}</span>
      </div>
      ${this.#setupLine(entry)}
      <p class="dim small" data-field="room">${entryRoomText(entry)}</p>
      ${entry.refused.map((line) => html`<p class="problem small" data-field="refused">refused: ${line}</p>`)}
      ${entry.warnings.map((line) => html`<p class="warn small" data-field="warning">warning: ${line}</p>`)}
      ${entry.wrap_marks_note ? html`<p class="warn small" data-field="wrap-marks">${entry.wrap_marks_note}</p>` : nothing}
    </li>`;
  }

  /** The setup a lane's runs start from, with Edit to its side sheet on Home; `no setup`
   * for a lane that names none, and the name alone for one that names no preset. */
  #setupLine(entry: QueueEntry) {
    const setup = laneSetup(entry);
    if (setup === null) {
      return html`<p class="dim small" data-field="setup">${entry.preset ? `${SETUP_WORD} ${entry.preset}` : NO_SETUP}</p>`;
    }
    return html`<p class="small" data-field="setup">${SETUP_WORD} <span data-field="setup-name">${setup.where}</span>
      <a href=${`/m/ui/${setup.route}`} data-act="edit-setup" aria-label=${`${EDIT_SETUP} ${setup.where}`}
        @click=${(event: MouseEvent) => this.#editSetup(event, setup.route)}>${EDIT_SETUP}</a></p>`;
  }

  #editSetup(event: MouseEvent, route: string): void {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    navigate("ui", route);
  }

  #runningPart(jobs: QueueJob[], counts: QueueCounts | null) {
    const sessions = installed("sessions");
    const counted = countsText(counts);
    return html`<section class="group" data-section="running">
      <h3>Running${counted ? html`<span class="count" data-field="counts">${counted}</span>` : nothing}</h3>
      ${jobs.length === 0
        ? html`<p class="dim small" data-line="no-running">No running jobs.</p>`
        : html`<ul>${repeat(jobs, (job) => job.seq, (job) => this.#runningRow(job, sessions))}</ul>`}
    </section>`;
  }

  #runningRow(job: QueueJob, sessions: boolean) {
    const expanded = this.openSeq === job.seq;
    const link = sessionLink({
      request_id: job.request_id,
      session_id: job.session_id,
      harness: job.run_harness ?? job.harness,
    }, sessions);
    const kind = job.harness !== "command" && job.run_harness
      ? job.run_harness : jobKindText(job);
    const since = shortStamp(job.since ?? job.updated_at, times);
    const boundLine = runBoundText(job, times);
    return html`<li data-job=${job.job_id} data-seq=${String(job.seq)}
        data-harness=${job.harness} data-state=${job.state}>
      <button type="button" class="toggle" aria-expanded=${String(expanded)}
          @click=${() => this.#toggleJob(job)}>
        <span class="name">${job.job_id}</span>
        <span class="kind">${kind}</span>
        <span class="state">${job.ended_by_hand ? "ending" : job.state}</span>
      </button>
      <div class="meta small dim" data-field="meta">
        ${job.watcher ? html`<span class="badge" data-badge="watcher">watcher</span>` : nothing}
        ${job.entry ? html`<span>on ${job.entry}</span>` : nothing}
        ${job.model ? html`<span>model ${job.model}</span>` : nothing}
        ${since ? html`<span>since ${since}</span>` : nothing}
        ${boundLine ? html`<span data-field="ends-by">${boundLine}</span>` : nothing}
        ${job.ended_by_hand ? html`<span class="warn">ended by hand; session still runs</span>` : nothing}
        ${job.count ? html`<span data-field="count">${job.count}</span>` : nothing}
        ${link ? html`<a data-link="session" href=${placeHref(link)}
            @click=${(event: MouseEvent) => this.#go(event, link)}>${link.label}</a>` : nothing}
      </div>
      ${this.#noticesPart(job)}
      <code class="folder">${job.cwd}</code>
      ${expanded ? this.#detailPart(job, sessions) : nothing}
    </li>`;
  }

  #waitingPart(jobs: QueueJob[], walked: number) {
    const sessions = installed("sessions");
    return html`<section class="group" data-section="waiting">
      <h3>Waiting</h3>
      ${jobs.length === 0
        ? html`<p class="dim small" data-line="no-waiting">No waiting jobs.</p>`
        : html`<ul>${repeat(jobs, (job) => job.seq, (job) => this.#waitingRow(job, walked, sessions))}</ul>`}
    </section>`;
  }

  #waitingRow(job: QueueJob, walked: number, sessions: boolean) {
    const expanded = this.openSeq === job.seq;
    const kind = jobKindText(job);
    const busy = this.busySeq === job.seq;
    const err = this.actErrors.get(job.seq) ?? null;
    const held = job.state === "held";
    return html`<li data-job=${job.job_id} data-seq=${String(job.seq)}
        data-harness=${job.harness} data-state=${job.state}>
      <button type="button" class="toggle" aria-expanded=${String(expanded)}
          @click=${() => this.#toggleJob(job)}>
        <span class="name">${job.job_id}</span>
        <span class="kind">${kind}</span>
        <span class="state">${job.state}</span>
      </button>
      <div class="meta small dim" data-field="meta">
        ${job.moved_first ? html`<span class="badge first" data-badge="first">first</span>` : nothing}
        <span data-field="position">${positionText(job, walked)}</span>
        <span>work ${job.work}</span>
      </div>
      ${job.reason ? html`<p class="dim small" data-field="reason">${job.reason}</p>` : nothing}
      ${this.#noticesPart(job)}
      <code class="folder">${job.cwd}</code>
      <div class="acts" data-field="acts">
        ${held
          ? html`<button type="button" class="act" data-act="release" ?disabled=${busy}
              @click=${() => void this.#act(job, "release")}>Release</button>`
          : html`<button type="button" class="act" data-act="hold" ?disabled=${busy}
              @click=${() => void this.#act(job, "hold")}>Hold</button>`}
        <button type="button" class="act" data-act="remove" ?disabled=${busy}
            @click=${() => void this.#act(job, "remove")}>Remove</button>
      </div>
      ${err ? html`<p class="problem small" data-field="act-error">${err}</p>` : nothing}
      ${expanded ? this.#detailPart(job, sessions) : nothing}
    </li>`;
  }

  #endedPart(jobs: QueueJob[]) {
    const sessions = installed("sessions");
    return html`<section class="group" data-section="ended">
      <h3>Last ended</h3>
      ${jobs.length === 0
        ? html`<p class="dim small" data-line="no-ended">No ended jobs.</p>`
        : html`<ul>${repeat(jobs, (job) => job.seq, (job) => this.#endedRow(job, sessions))}</ul>`}
    </section>`;
  }

  #endedRow(job: QueueJob, sessions: boolean) {
    const expanded = this.openSeq === job.seq;
    const kind = jobKindText(job);
    const endedAt = shortStamp(job.ended_at, times);
    return html`<li data-job=${job.job_id} data-seq=${String(job.seq)}
        data-harness=${job.harness} data-state=${job.state}>
      <button type="button" class="toggle" aria-expanded=${String(expanded)}
          @click=${() => this.#toggleJob(job)}>
        <span class="name">${job.job_id}</span>
        <span class="kind">${kind}</span>
        <span class="state">${job.state}</span>
      </button>
      <div class="meta small dim" data-field="meta">
        <span>work ${job.work}</span>
        ${job.entry ? html`<span>on ${job.entry}</span>` : nothing}
        ${endedAt ? html`<span>ended ${endedAt}</span>` : nothing}
      </div>
      ${job.reason ? html`<p class="${job.state === "failed" ? "problem" : "dim"} small" data-field="reason">${job.reason}</p>` : nothing}
      ${this.#noticesPart(job)}
      ${expanded ? this.#detailPart(job, sessions) : nothing}
    </li>`;
  }

  #noticesPart(job: QueueJob) {
    return job.notices.map((notice) => {
      const owner = notice.owner.name
        ? `owner ${notice.owner.name} ${notice.owner.state ?? notice.state}` : `owner ${notice.state}`;
      const copies = notice.copies.map((copy) => `${copy.name} ${copy.state}`).join(", ");
      return html`<p class="notice small" data-notice=${notice.kind} data-resolved=${String(notice.resolved)}>
        ${notice.kind}: ${owner}${copies ? `; copies ${copies}` : ""}; ${notice.resolved ? "resolved" : "unresolved"}
      </p>`;
    });
  }

  #detailPart(job: QueueJob, sessions: boolean) {
    const state = this.detail;
    if (state === null || state.seq !== job.seq || state.loading) {
      return html`<div class="detail" data-detail=${job.job_id}><p class="dim">Reading job details…</p></div>`;
    }
    if (state.error !== null) {
      return html`<div class="detail" data-detail=${job.job_id}><p class="problem">${state.error}</p></div>`;
    }
    const item = state.item;
    if (item === null) {
      return html`<div class="detail" data-detail=${job.job_id}><p class="dim">Job details unavailable.</p></div>`;
    }
    return html`<div class="detail" data-detail=${item.job_id}>
      <div data-detail-part="settings">
        <h4>Settings</h4>
        <div class="kv">
          <div class="kv-row"><span class="kv-k">work</span><span class="kv-v">${item.work}</span></div>
          <div class="kv-row"><span class="kv-k">harness</span><span class="kv-v">${item.harnesses ? item.harnesses.join(", ") : item.harness}</span></div>
          <div class="kv-row"><span class="kv-k">chain</span><span class="kv-v">${item.chain}</span></div>
          <div class="kv-row"><span class="kv-k">notify</span><span class="kv-v">${item.notify ?? "none"}</span></div>
          <div class="kv-row"><span class="kv-k">folder</span><span class="kv-v"><code>${item.cwd}</code></span></div>
          <div class="kv-row"><span class="kv-k">added</span><span class="kv-v">${shortStamp(item.created_at, times)} by ${item.actor}</span></div>
          <div class="kv-row"><span class="kv-k">wall clock</span><span class="kv-v">${item.wall_clock_note}</span></div>
          ${item.argv ? html`<div class="kv-row"><span class="kv-k">argv</span><span class="kv-v"><code>${item.argv.join(" ")}</code></span></div>` : nothing}
          ${item.settings.map((row) => html`<div class="kv-row"><span class="kv-k">${row.name}</span><span class="kv-v">${row.value}</span></div>`)}
        </div>
      </div>
      ${item.brief !== null ? html`<div data-detail-part="brief">
        <h4>Brief</h4>
        <pre class="brief">${item.brief || "(empty)"}</pre>
      </div>` : nothing}
      <div data-detail-part="runs">
        <h4>Runs &amp; hand-offs</h4>
        ${item.runs.length === 0
          ? html`<p class="dim small">No runs yet.</p>`
          : html`<ul class="sublist">${item.runs.map((run) => this.#runDetail(run, sessions))}</ul>`}
      </div>
      <div data-detail-part="events">
        <h4>Events</h4>
        ${item.events.length === 0
          ? html`<p class="dim small">No events recorded.</p>`
          : html`<ul class="sublist">${item.events.map((event) => html`<li data-event=${event.kind}><code>${event.line}</code></li>`)}</ul>`}
      </div>
    </div>`;
  }

  #runDetail(run: QueueRun, sessions: boolean) {
    const link = sessionLink({
      request_id: run.request_id,
      session_id: run.session_id,
      harness: run.harness,
    }, sessions);
    return html`<li data-run=${run.n !== null ? String(run.n) : ""}>
      <div class="meta small">
        <strong>run ${run.n ?? "?"}</strong>
        ${run.entry ? html`<span>on ${run.entry}</span>` : nothing}
        ${run.harness ? html`<span>${run.harness}</span>` : nothing}
        ${run.model ? html`<span>model ${run.model}</span>` : nothing}
        ${run.outcome ? html`<span>${run.outcome}${run.end_reason ? ` (${run.end_reason})` : ""}</span>` : nothing}
        ${run.exit_status ? html`<span>${run.exit_status}</span>` : nothing}
        ${link ? html`<a href=${placeHref(link)} @click=${(event: MouseEvent) => this.#go(event, link)}>${link.label}</a>` : nothing}
      </div>
      ${run.bound_words ? html`<p class="dim small">${run.bound_words}</p>` : nothing}
      ${run.run_log ? html`<p class="dim small">run log: <code>${run.run_log}</code></p>` : nothing}
      ${run.handoff_path ? html`<p class="dim small" data-field="handoff">hand-off <code>${run.handoff_path}</code>: ${run.handoff_first_line ?? run.handoff_note ?? "none written"}</p>` : nothing}
    </li>`;
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, LauncherQueue);
