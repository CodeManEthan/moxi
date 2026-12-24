// <moxi-projects-home-projects>: Home's Projects section (`home_as: "projects"`).
//
// Shows as many project tiles as fit one row at the column's width, ordered by last
// activity, with `All N projects` (opening the Projects page) and `Add project` (opening
// the add form in a dialog). Each tile opens the project on the Projects page
// (`open/<key>`). With no projects yet it shows the empty state with `Add project`.
//
// Reports `moxi-home-row` to Home for the count line's `couldn't read` notice: `unread:
// true` while `/api/projects` fails, cleared once a good read arrives, and `null` if
// projects goes away (404). Never reports `needs`.

import { css, html, LitElement, nothing } from "lit";
import { api, navigate, times } from "/m/ui/client.js";

import "./add.ts";
import { CHANGED, Feed, parseListing } from "./feed.ts";
import type { Listing } from "./feed.ts";
import { homeProjectsView, tilesThatFit } from "./home-projects-model.ts";
import { BASE } from "./styles.ts";

const TAG = "moxi-projects-home-projects";
const HOME_ROW = "moxi-home-row";

const STYLES = [BASE, css`
  :host { display: block; min-width: 0; font-size: 14px; line-height: 1.45; }
  .sh { display: flex; align-items: center; flex-wrap: wrap; gap: 8px 12px; margin: 0 0 8px; min-height: 30px; }
  .sh h2 { margin: 0; font-size: 15px; font-weight: 600; }
  .sp { flex: 1 1 auto; }
  a.lk { color: var(--moxi-accent); font-size: 13px; font-weight: 600; text-decoration: none; white-space: nowrap; }
  a.lk:hover { text-decoration: underline; }
  button.bt { display: inline-flex; align-items: center; justify-content: center; gap: 6px; min-height: 30px;
              padding: 3px 12px; border: 1px solid var(--moxi-border-strong); border-radius: 6px;
              background: var(--moxi-bg-raised); color: var(--moxi-text); font-size: 13px; font-weight: 600;
              white-space: nowrap; flex: none; }
  button.bt:hover:not(:disabled) { background: var(--moxi-bg-hover); }
  .pjs { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px; }
  .pjs[data-cols="1"] { grid-template-columns: repeat(1, minmax(0, 1fr)); }
  .pjs[data-cols="2"] { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .pjs[data-cols="3"] { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  .pjs[data-cols="4"] { grid-template-columns: repeat(4, minmax(0, 1fr)); }
  .pjs[data-cols="5"] { grid-template-columns: repeat(5, minmax(0, 1fr)); }
  .pjs[data-cols="6"] { grid-template-columns: repeat(6, minmax(0, 1fr)); }
  a.pj { display: flex; align-items: center; flex-wrap: wrap; gap: 4px 10px; min-width: 0; min-height: 44px;
         padding: 10px 12px; border: 1px solid var(--moxi-border); border-radius: 10px;
         background: var(--moxi-bg-raised); color: var(--moxi-text); text-decoration: none; }
  a.pj:hover { border-color: var(--moxi-border-strong); background: var(--moxi-bg-hover); }
  a.pj moxi-ui-icon { color: var(--moxi-text-dim); flex: none; }
  a.pj .name { font-size: 14.5px; font-weight: 600; min-width: 0; overflow-wrap: anywhere; }
  a.pj .meta { margin-left: auto; color: var(--moxi-text-dim); font-size: 13px; overflow-wrap: anywhere; }
  .empty { display: flex; align-items: center; flex-wrap: wrap; gap: 12px 14px; padding: 16px 18px;
           border-radius: 10px; background: var(--moxi-bg-sunken); }
  .empty .ri { display: grid; place-items: center; width: 40px; height: 40px; flex: none;
               border: 1px solid var(--moxi-border); border-radius: 50%; color: var(--moxi-text-dim); }
  .empty p { flex: 1 1 200px; min-width: 0; margin: 0; }
  .empty p b { font-weight: 600; }
  .scrim { position: fixed; inset: 0; z-index: 8; display: grid; place-items: start center;
           padding: 72px 12px 24px; overflow: auto;
           background: rgb(0 0 0 / 0.42); /* colour-fixed: it darkens whatever lies beneath */ }
  .dlg { width: 560px; max-width: calc(100vw - 24px); background: var(--moxi-bg);
         border: 1px solid var(--moxi-border-strong); border-radius: 12px;
         box-shadow: 0 24px 60px rgb(0 0 0 / 0.35); /* colour-fixed: dialog elevation shadow */
         padding: 20px 22px 18px; }
`];

export class HomeProjects extends LitElement {
  static styles = STYLES;

  static properties = {
    dialogOpen: { state: true },
    widthPx: { state: true },
  };

  dialogOpen = false;
  widthPx = 0;

  #feed: Feed<Listing> | null = null;
  #observer: ResizeObserver | null = null;
  #trigger: HTMLElement | null = null;
  #again = (): void => {
    void this.#feed?.refresh();
  };
  #shown = (): void => {
    if (document.visibilityState === "visible") void this.#feed?.refresh();
  };

  connectedCallback(): void {
    super.connectedCallback();
    this.#feed = new Feed<Listing>(() => api("projects", "api/projects"), parseListing, () => this.#onFeed());
    void this.#feed.refresh();
    document.addEventListener(CHANGED, this.#again);
    document.addEventListener("visibilitychange", this.#shown);
    if (typeof ResizeObserver !== "undefined") {
      this.#observer = new ResizeObserver((entries) => {
        const next = entries[0]?.contentRect.width ?? 0;
        if (next > 0 && tilesThatFit(next) !== tilesThatFit(this.widthPx)) {
          this.widthPx = next;
        } else if (this.widthPx === 0 && next > 0) {
          this.widthPx = next;
        }
      });
      this.#observer.observe(this);
    }
  }

  disconnectedCallback(): void {
    super.disconnectedCallback();
    this.#feed?.close();
    this.#feed = null;
    this.#observer?.disconnect();
    this.#observer = null;
    document.removeEventListener(CHANGED, this.#again);
    document.removeEventListener("visibilitychange", this.#shown);
  }

  #onFeed(): void {
    const feed = this.#feed;
    if (feed === null) return;
    if (feed.gone) this.#report(null);
    else if (feed.failure !== null) this.#report({ parts: [], unread: true });
    else if (feed.value !== null) this.#report({ parts: [] });
    this.requestUpdate();
  }

  #report(detail: { parts: never[]; unread?: boolean } | null): void {
    this.dispatchEvent(new CustomEvent(HOME_ROW, { bubbles: true, composed: true, detail }));
  }

  #openAll = (event: MouseEvent): void => {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    navigate("projects", "");
  };

  #openProject(event: MouseEvent, route: string): void {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    navigate("projects", route);
  }

  #openAdd = (event: Event): void => {
    this.#trigger = event.currentTarget as HTMLElement | null;
    this.dialogOpen = true;
    void this.updateComplete.then(() => {
      this.renderRoot.querySelector<HTMLElement>("moxi-projects-add")?.focus();
    });
  };

  #closeAdd = (): void => {
    this.dialogOpen = false;
    const target = this.#trigger;
    this.#trigger = null;
    if (target !== null && target.isConnected) target.focus();
  };

  #onAdded = (event: Event): void => {
    const detail = (event as CustomEvent<{ hasNotices?: boolean }>).detail;
    if (detail?.hasNotices !== true) this.#closeAdd();
  };

  #scrimClick = (event: MouseEvent): void => {
    if (event.target === event.currentTarget) this.#closeAdd();
  };

  #dialogKeys = (event: KeyboardEvent): void => {
    if (event.key !== "Escape") return;
    event.stopPropagation();
    this.#closeAdd();
  };

  render() {
    const feed = this.#feed;
    if (feed === null || feed.gone) return nothing;
    if (feed.loading && feed.value === null) return nothing;
    if (feed.value === null) {
      return html`<div class="sh"><h2>Projects</h2></div>
        <p class="dim" data-line="failed">Projects couldn't be read right now.</p>`;
    }
    const projects = feed.value.projects;
    const width = this.widthPx > 0 ? this.widthPx : this.getBoundingClientRect().width;
    const view = homeProjectsView(projects, width, { now: Date.now() / 1000, times });
    return html`${projects.length === 0 ? this.#empty() : this.#row(view)}
      ${this.dialogOpen ? this.#dialog() : nothing}`;
  }

  #empty() {
    return html`<div class="sh"><h2>Projects</h2></div>
      <div class="empty" data-part="empty">
        <span class="ri"><moxi-ui-icon name="project"></moxi-ui-icon></span>
        <p><b>No projects yet</b><br>
          <span class="dim">Add a folder you work in, and you can start sessions in it from here.</span></p>
        <button type="button" class="bt" data-action="add" @click=${this.#openAdd}>
          <moxi-ui-icon name="add"></moxi-ui-icon>Add project
        </button>
      </div>`;
  }

  #row(view: ReturnType<typeof homeProjectsView>) {
    return html`<div class="sh">
        <h2>Projects</h2>
        <a class="lk" data-action="all" href="/m/projects/" @click=${this.#openAll}>${view.allLabel}</a>
        <span class="sp"></span>
        <button type="button" class="bt" data-action="add" @click=${this.#openAdd}>
          <moxi-ui-icon name="add"></moxi-ui-icon>Add project
        </button>
      </div>
      <div class="pjs" data-part="tiles" data-cols=${String(view.columns)}>
        ${view.tiles.map((tile) => html`<a class="pj" data-project=${tile.key} href=${tile.href}
          @click=${(event: MouseEvent) => this.#openProject(event, tile.route)}>
          <moxi-ui-icon name="project"></moxi-ui-icon>
          <span class="name">${tile.key}</span>
          ${tile.meta !== "" ? html`<span class="meta">${tile.meta}</span>` : nothing}
        </a>`)}
      </div>`;
  }

  #dialog() {
    return html`<div class="scrim" data-part="add-dialog" @click=${this.#scrimClick} @keydown=${this.#dialogKeys}>
      <div class="dlg" role="dialog" aria-modal="true" aria-label="Add a project">
        <moxi-projects-add bare cancelable @moxi-projects-add-cancel=${this.#closeAdd}
          @moxi-projects-added=${this.#onAdded}></moxi-projects-add>
      </div>
    </div>`;
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, HomeProjects);
