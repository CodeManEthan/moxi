// The run queue on Home and on the launcher's page. It reads `/api/queue`, follows the
// `queue` topic, and shows command jobs with `command` where an agent job shows its
// harness. A command's first three argv words follow that label.

import { css, html, LitElement, nothing } from "lit";
import { repeat } from "lit/directives/repeat.js";
import { api, gateway, subscribe } from "./client.ts";

import { Feed, parseQueue } from "./feed.ts";
import type { QueueJob, QueueJobs } from "./feed.ts";

const TAG = "moxi-launcher-queue";

function unfinished(job: QueueJob): boolean {
  return !["done", "failed", "removed"].includes(job.state);
}

export class LauncherQueue extends LitElement {
  static styles = css`
    :host { display: block; min-width: 0; font-size: 14px; color: var(--moxi-text); }
    * { box-sizing: border-box; }
    .head { display: flex; align-items: baseline; justify-content: space-between; gap: 12px;
            padding-left: 6px; border-left: 3px solid var(--moxi-accent); }
    h2 { margin: 0; font-size: 14px; font-weight: 600; }
    .count, .dim { color: var(--moxi-text-dim); }
    .count { margin-left: 8px; font-weight: 400; }
    p { margin: 6px 0 0; overflow-wrap: anywhere; }
    ul { display: grid; gap: 0; margin: 8px 0 0; padding: 0; list-style: none; }
    li { display: grid; gap: 2px; min-width: 0; padding: 7px 2px; border-top: 1px solid var(--moxi-border); }
    .line { display: flex; align-items: baseline; gap: 8px; min-width: 0; }
    .name { flex: 0 1 10em; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .kind { flex: 1 1 auto; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
            color: var(--moxi-text-dim); }
    .state { flex: none; color: var(--moxi-text-dim); }
    li[data-state="failed"] .state, .problem { color: var(--moxi-error); }
    code { font-family: var(--moxi-font-mono); font-size: 12px; overflow-wrap: anywhere; }
    .folder { color: var(--moxi-text-dim); }
    .notice { color: var(--moxi-text-dim); }
    .notice[data-resolved="false"] { color: var(--moxi-error); }
  `;

  static properties = { open: { type: Boolean, reflect: true } };

  open = false;
  #feed: Feed<QueueJobs> | null = null;
  #stop: (() => void) | null = null;
  #shown = (): void => {
    if (document.visibilityState === "visible") void this.#feed?.refresh();
  };

  connectedCallback(): void {
    super.connectedCallback();
    if (gateway()) return;
    const feed = new Feed<QueueJobs>(() => api("launcher", "api/queue"), parseQueue,
                                     () => this.requestUpdate());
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
    document.removeEventListener("visibilitychange", this.#shown);
  }

  render() {
    if (gateway()) return nothing;
    const feed = this.#feed;
    const value = feed?.value ?? null;
    const live = value?.state === "up" ? value.jobs.filter(unfinished) : [];
    const rows = this.open && value?.state === "up" ? value.jobs : live.slice(0, 4);
    let status: unknown = nothing;
    if (feed === null || (feed.loading && value === null)) status = html`<p class="dim">Reading the queue…</p>`;
    else if (feed.failure !== null) status = html`<p class="problem">The queue could not be read: ${feed.failure.why}.</p>`;
    else if (value?.state === "error") status = html`<p class="problem">The queue could not be read: ${value.detail}</p>`;
    else if (rows.length === 0) status = html`<p class="dim" data-line="empty">No queued jobs.</p>`;
    return html`<div class="head"><h2>Queue <span class="count">${live.length} waiting or running</span></h2></div>
      ${status}
      ${rows.length ? html`<ul>${repeat(rows, (job) => job.job_id, (job) => this.#row(job))}</ul>` : nothing}`;
  }

  #row(job: QueueJob) {
    const kind = job.harness === "command"
      ? `command${job.summary ? ` · ${job.summary}` : ""}` : job.harness;
    return html`<li data-job=${job.job_id} data-harness=${job.harness} data-state=${job.state}>
      <div class="line"><span class="name">${job.job_id}</span><span class="kind">${kind}</span>
        <span class="state">${job.state}</span></div>
      ${job.reason ? html`<p class="dim">${job.reason}</p>` : nothing}
      ${job.notices.map((notice) => {
        const owner = notice.owner.name
          ? `owner ${notice.owner.name} ${notice.owner.state ?? notice.state}` : `owner ${notice.state}`;
        const copies = notice.copies.map((copy) => `${copy.name} ${copy.state}`).join(", ");
        return html`<p class="notice" data-notice=${notice.kind} data-resolved=${String(notice.resolved)}>
          ${notice.kind}: ${owner}${copies ? `; copies ${copies}` : ""}; ${notice.resolved ? "resolved" : "unresolved"}
        </p>`;
      })}
      ${this.open ? html`<code class="folder">${job.cwd}</code>` : nothing}
    </li>`;
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, LauncherQueue);
