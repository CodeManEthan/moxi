// <moxi-projects-home-projects>: Home's Projects section (`home_as: "projects"`).
//
// Shows as many project tiles as fit one row at the column's width: the pinned projects
// first, in the pins' order, then the rest by last activity (running sessions first, then
// newest launch or project time), with
// `All N projects` (opening the Projects page) and `Add project` (opening the add form in
// a modal `<dialog>`). Each tile opens the project on the Projects page (`open/<key>`).
// With no projects yet it shows the empty state with `Add project`.
//
// The window closes when the person closes it (Escape, a click outside, Cancel or Close)
// or, once the form's `ENDED_EVENT` says all the press started has ended with nothing to
// read; it stays with the lines when there are some. `ADDED_EVENT`, the hand-over, closes
// nothing. Closed while the form is still `sending`, the form is only hidden: it stays in
// the page, so its GitHub request still follows the add and the hand-over still reaches
// the launch box, and `Add project` shows the same window again. When the form then ends
// with the window closed, its lines show under the Projects heading, or "Added NAME and
// made its GitHub repo." when that was asked for with nothing to read, with a Close button.
//
// The pins are ui's, of the kind `project` with the key as key and label, heard through
// `pins` while the row is connected; a pin of a project that isn't there is passed over.
// The row first draws once both its read and the pins are in, or `PINS_WAIT_MS` after its
// read. A change of the pins moves the tiles at once, and the focus stays where it was.
// On reconnect it keeps its last answer, pins and launcher activity while it reads again.
//
// When launcher is installed it makes at most two optional reads for all projects
// (`/api/running` and one page of `/api/launches?limit=200` on desktop), falling back to
// projects' own time with no error when launcher is absent, older or fails.
//
// Reports `moxi-home-row` to Home for the count line's `couldn't read` notice: `unread:
// true` while `/api/projects` fails, cleared once a good read arrives, and `null` if
// projects goes away (404). Never reports `needs`.

import { css, html, LitElement, nothing } from "lit";
import type { PropertyValues } from "lit";
import { repeat } from "lit/directives/repeat.js";
import { api, gateway, installed, navigate, pins, times } from "/m/ui/client.js";
import type { Pin } from "/m/ui/client.js";

import "./add.ts";
import { CHANGED, Feed, parseListing } from "./feed.ts";
import type { Listing } from "./feed.ts";
import {
  homeProjectsView, LAUNCHES_PATH, parseLauncherLaunches, parseLauncherRunning, PIN_KIND, RUNNING_PATH, tilesThatFit,
  withLauncherActivity,
} from "./home-projects-model.ts";
import type { RunningActivity } from "./home-projects-model.ts";
import { BASE } from "./styles.ts";

const TAG = "moxi-projects-home-projects";
const HOME_ROW = "moxi-home-row";
/** How long after the row's own read its first tiles wait for the pins, at most. */
const PINS_WAIT_MS = 500;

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
  .said { display: flex; align-items: flex-start; gap: 10px 14px; margin: 0 0 10px; padding: 8px 10px 8px 12px;
          border-left: 3px solid var(--moxi-border-strong); background: var(--moxi-bg-sunken); border-radius: 6px; }
  .said .lines { display: grid; gap: 2px; flex: 1 1 auto; min-width: 0; }
  .said p { margin: 0; overflow-wrap: anywhere; }
  dialog.dlg { margin: 72px auto auto; padding: 0; border: 0; background: transparent;
               width: 560px; max-width: calc(100vw - 24px); max-height: calc(100vh - 96px);
               overflow: visible; color: var(--moxi-text); }
  dialog.dlg::backdrop { background: rgb(0 0 0 / 0.42); /* colour-fixed: it darkens whatever lies beneath */ }
  .dlg-box { background: var(--moxi-bg); border: 1px solid var(--moxi-border-strong);
             border-radius: 12px; max-height: calc(100vh - 96px); overflow: auto;
             box-shadow: 0 24px 60px rgb(0 0 0 / 0.35); /* colour-fixed: dialog elevation shadow */
             padding: 20px 22px 18px; }
`];

function isFocusable(el: HTMLElement): boolean {
  if (el.tabIndex < 0) return false;
  if (el instanceof HTMLButtonElement || el instanceof HTMLInputElement
      || el instanceof HTMLSelectElement || el instanceof HTMLTextAreaElement) {
    return !el.disabled && (el instanceof HTMLInputElement ? el.type !== "hidden" : true);
  }
  if (el instanceof HTMLAnchorElement) return el.hasAttribute("href");
  return el.hasAttribute("tabindex");
}

/** Collects every visible, enabled control in Tab order inside `root`, crossing open
 * shadow roots and collapsing each radio group to its checked (or first) radio. */
function focusablesIn(root: ParentNode): HTMLElement[] {
  const out: HTMLElement[] = [];
  const radios = new Map<string, HTMLInputElement[]>();
  const walk = (node: ParentNode): void => {
    for (const child of node.children) {
      const el = child as HTMLElement;
      if (el.hasAttribute("hidden") || el.getAttribute("aria-hidden") === "true") continue;
      const style = getComputedStyle(el);
      if (style.display === "none" || style.visibility === "hidden") continue;
      if (el.shadowRoot !== null) walk(el.shadowRoot);
      if (el instanceof HTMLInputElement && el.type === "radio" && el.name !== "") {
        if (!el.disabled && el.tabIndex >= 0) {
          const group = radios.get(el.name);
          if (group === undefined) {
            radios.set(el.name, [el]);
            out.push(el);
          } else {
            group.push(el);
          }
        }
        continue;
      }
      if (isFocusable(el)) out.push(el);
      walk(el);
    }
  };
  walk(root);
  return out.map((el) => {
    if (el instanceof HTMLInputElement && el.type === "radio" && el.name !== "") {
      const group = radios.get(el.name);
      return group?.find((item) => item.checked) ?? el;
    }
    return el;
  });
}

function deepActiveElement(): Element | null {
  let current: Element | null = document.activeElement;
  while (current !== null && current.shadowRoot !== null && current.shadowRoot.activeElement !== null) {
    current = current.shadowRoot.activeElement;
  }
  return current;
}

export class HomeProjects extends LitElement {
  static styles = STYLES;

  static properties = {
    dialogOpen: { state: true },
    widthPx: { state: true },
    pinned: { state: true },
    drawn: { state: true },
    kept: { state: true },
    outcome: { state: true },
  };

  dialogOpen = false;
  widthPx = 0;
  /** The projects' pins as the shell last gave them, or null until it has. */
  pinned: Pin[] | null = null;
  /** Whether the row draws: once the pins are heard, or `PINS_WAIT_MS` after the row's own
   * read, so tiles don't change places as the page opens. */
  drawn = false;
  /** Whether the closed window's form is kept in the page while its press is out. */
  kept = false;
  /** The lines an add that ended with the window closed left to read, or null. */
  outcome: string[] | null = null;

  #feed: Feed<Listing> | null = null;
  #running: Map<string, RunningActivity> | null = null;
  #launches: Map<string, string> | null = null;
  #launcherOut = false;
  #launcherAgain = false;
  #observer: ResizeObserver | null = null;
  #trigger: HTMLElement | null = null;
  #stopPins: (() => void) | null = null;
  #drawLater: ReturnType<typeof setTimeout> | undefined;
  #again = (): void => {
    void this.#feed?.refresh();
    void this.#readLauncher();
  };
  #shown = (): void => {
    if (document.visibilityState === "visible") {
      void this.#feed?.refresh();
      void this.#readLauncher();
    }
  };

  connectedCallback(): void {
    super.connectedCallback();
    const previous = this.#feed;
    const feed = new Feed<Listing>(() => api("projects", "api/projects"), parseListing, () => this.#onFeed());
    if (previous !== null) {
      feed.value = previous.value;
      feed.failure = previous.failure;
      feed.gone = previous.gone;
      feed.loading = previous.loading;
      if (feed.value !== null) this.drawn = true;
    }
    this.#feed = feed;
    void feed.refresh();
    void this.#readLauncher();
    this.#stopPins = pins((list) => {
      this.pinned = list.filter((one) => one.kind === PIN_KIND);
      this.drawn = true;
    });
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
    this.#launcherOut = false;
    this.#launcherAgain = false;
    this.#stopPins?.();
    this.#stopPins = null;
    clearTimeout(this.#drawLater);
    this.#drawLater = undefined;
    this.#observer?.disconnect();
    this.#observer = null;
    document.removeEventListener(CHANGED, this.#again);
    document.removeEventListener("visibilitychange", this.#shown);
  }

  /** Optionally reads launcher's `/api/running` and one page of `/api/launches` (at most
   * two reads for all projects). One pass at a time; a read that fails or is absent leaves
   * projects' own time in place with no error on Home. */
  async #readLauncher(): Promise<void> {
    const feed = this.#feed;
    if (feed === null || !installed("launcher")) return;
    if (this.#launcherOut) {
      this.#launcherAgain = true;
      return;
    }
    this.#launcherOut = true;
    try {
      do {
        this.#launcherAgain = false;
        const safeApi = (path: string) => api("launcher", path).catch(() => ({ status: 0, data: null }));
        const [runningRes, launchesRes] = await Promise.all([
          safeApi(RUNNING_PATH),
          gateway() ? Promise.resolve(null) : safeApi(LAUNCHES_PATH),
        ]);
        if (!this.isConnected || this.#feed !== feed) return;
        this.#running = runningRes.status === 200 ? parseLauncherRunning(runningRes.data) : null;
        this.#launches = launchesRes !== null && launchesRes.status === 200
          ? parseLauncherLaunches(launchesRes.data) : null;
        this.requestUpdate();
      } while (this.#launcherAgain);
    } finally {
      if (this.#feed === feed) this.#launcherOut = false;
    }
  }

  #onFeed(): void {
    const feed = this.#feed;
    if (feed === null) return;
    if (feed.gone) this.#report(null);
    else if (feed.failure !== null) this.#report({ parts: [], unread: true });
    else if (feed.value !== null) this.#report({ parts: [] });
    if (feed.value !== null && !this.drawn && this.#drawLater === undefined) {
      this.#drawLater = setTimeout(() => {
        this.drawn = true;
      }, PINS_WAIT_MS);
    }
    this.requestUpdate();
  }

  /** Draws, keeping the focus on the element that held it while the tiles move. */
  protected update(changed: PropertyValues<this>): void {
    const root = this.renderRoot as ShadowRoot | undefined;
    const focused = root?.activeElement instanceof HTMLElement ? root.activeElement : null;
    super.update(changed);
    if (focused !== null && focused.isConnected && root?.activeElement !== focused) focused.focus({ preventScroll: true });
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
    this.outcome = null;
    this.dialogOpen = true;
    void this.updateComplete.then(() => {
      const dialog = this.renderRoot.querySelector<HTMLDialogElement>("dialog.dlg");
      if (dialog !== null && !dialog.open) dialog.showModal();
      this.renderRoot.querySelector<HTMLElement>("moxi-projects-add")?.focus();
    });
  };

  #closeAdd = (): void => {
    const dialog = this.renderRoot.querySelector<HTMLDialogElement>("dialog.dlg");
    if (dialog !== null && dialog.open) dialog.close();
    this.kept = this.renderRoot.querySelector<HTMLElement & { sending?: boolean }>("moxi-projects-add")?.sending === true;
    this.dialogOpen = false;
    const target = this.#trigger;
    this.#trigger = null;
    if (target !== null && target.isConnected) target.focus();
  };

  #onEnded = (event: Event): void => {
    const detail = (event as CustomEvent<{ hasNotices?: boolean; lines?: string[]; key?: string | null;
                                           github?: boolean }>).detail;
    const lines = Array.isArray(detail?.lines) ? detail.lines.filter((line) => typeof line === "string") : [];
    if (this.dialogOpen) {
      if (detail?.hasNotices !== true) this.#closeAdd();
      this.kept = false;
      return;
    }
    this.kept = false;
    if (detail?.hasNotices === true) this.outcome = lines;
    else if (detail?.github === true && typeof detail.key === "string") {
      this.outcome = [`Added ${detail.key} and made its GitHub repo.`];
    }
  };

  #dialogClick = (event: MouseEvent): void => {
    if (event.target === event.currentTarget) this.#closeAdd();
  };

  #dialogCancel = (event: Event): void => {
    event.preventDefault();
    this.#closeAdd();
  };

  #dialogKeys = (event: KeyboardEvent): void => {
    if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      this.#closeAdd();
      return;
    }
    if (event.key !== "Tab" || event.altKey || event.ctrlKey || event.metaKey) return;
    const dialog = event.currentTarget as HTMLElement;
    const list = focusablesIn(dialog);
    if (list.length === 0) return;
    const active = deepActiveElement();
    const index = active instanceof HTMLElement ? list.indexOf(active) : -1;
    if (event.shiftKey) {
      if (index <= 0) {
        event.preventDefault();
        list[list.length - 1].focus();
      }
    } else if (index === -1 || index >= list.length - 1) {
      event.preventDefault();
      list[0].focus();
    }
  };

  render() {
    const feed = this.#feed;
    if (feed === null || feed.gone) return nothing;
    if (feed.loading && feed.value === null) return nothing;
    if (feed.value !== null && !this.drawn) return nothing;
    if (feed.value === null) {
      return html`<div class="sh"><h2>Projects</h2></div>
        <p class="dim" data-line="failed">Projects couldn't be read right now.</p>`;
    }
    const projects = withLauncherActivity(feed.value.projects, this.#running, this.#launches);
    const width = this.widthPx > 0 ? this.widthPx : this.getBoundingClientRect().width;
    const view = homeProjectsView(projects, width, { now: Date.now() / 1000, times }, this.pinned ?? []);
    return html`${projects.length === 0 ? this.#empty() : this.#row(view)}
      ${this.dialogOpen || this.kept ? this.#dialog() : nothing}`;
  }

  /** What an add that ended with the window closed left to read, under the heading. */
  #outcome() {
    if (this.outcome === null) return nothing;
    return html`<div class="said" data-part="outcome" role="status">
      <div class="lines">${this.outcome.map((line) => html`<p>${line}</p>`)}</div>
      <button type="button" class="bt" data-action="outcome-close" @click=${() => { this.outcome = null; }}>Close</button>
    </div>`;
  }

  #empty() {
    return html`<div class="sh"><h2>Projects</h2></div>
      ${this.#outcome()}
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
      ${this.#outcome()}
      <div class="pjs" data-part="tiles" data-cols=${String(view.columns)}>
        ${repeat(view.tiles, (tile) => tile.key, (tile) => html`<a class="pj" data-project=${tile.key} href=${tile.href}
          @click=${(event: MouseEvent) => this.#openProject(event, tile.route)}>
          <moxi-ui-icon name="project"></moxi-ui-icon>
          <span class="name">${tile.key}</span>
          ${tile.meta !== "" ? html`<span class="meta">${tile.meta}</span>` : nothing}
        </a>`)}
      </div>`;
  }

  #dialog() {
    return html`<dialog class="dlg" data-part="add-dialog" aria-label="Add a project"
      @click=${this.#dialogClick} @cancel=${this.#dialogCancel} @keydown=${this.#dialogKeys}>
      <div class="dlg-box">
        <moxi-projects-add bare cancelable @moxi-projects-add-cancel=${this.#closeAdd}
          @moxi-projects-add-ended=${this.#onEnded}></moxi-projects-add>
      </div>
    </dialog>`;
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, HomeProjects);
