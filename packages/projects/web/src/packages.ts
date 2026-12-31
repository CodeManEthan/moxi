// The packages list, as the add form and Edit draw it: under "What its agents are told
// about", one tick box per package that has a text at an agent's start, its name on the
// tick's line and the words ui's page shows for it under the name, dim, over the whole
// width, wrapped and never cut. The whole row is the tick's label. On a page that may not
// change the list the boxes are drawn off, with the note that says why. Edit adds its two
// lines below the list.
//
// `PackagesList` keeps the read and the ticks for the form that holds it, so they stay
// while More settings is folded. `read` asks `/api/packages`, for a project's key in Edit;
// a read that is out when another starts is dropped.

import { css, html, nothing } from "lit";
import { live } from "lit/directives/live.js";

import {
  NEXT_START, NOT_LAUNCHED, NOT_READ, packageWords, parsePackages, shownRows, ticksChanged, ticksOf, TOLD_ABOUT,
  TOLD_SAYS,
} from "./packages-model.ts";
import type { Packages } from "./packages-model.ts";

type Ask = (route: string) => Promise<{ status: number; data: unknown }>;

/** The list's look, for the styles of the form that draws it. */
export const PACKAGES_STYLES = css`
  .pk { display: grid; gap: 8px; min-width: 0; }
  .pk .pkh { font-weight: 600; color: var(--moxi-text); }
  .pk ul { display: grid; gap: 8px; margin: 0; padding: 0; list-style: none; }
  .pk label.pkg { display: grid; grid-template-columns: 16px minmax(0, 1fr); gap: 2px 8px; align-items: center;
                  min-width: 0; cursor: pointer; }
  .pk label.pkg input { margin: 0; accent-color: var(--moxi-accent); }
  .pk label.pkg .pkn { min-width: 0; overflow-wrap: anywhere; }
  .pk label.pkg .pkw { grid-column: 1 / -1; min-width: 0; color: var(--moxi-text-dim);
                       font-size: var(--moxi-font-size-sm); overflow-wrap: anywhere; white-space: normal; }
  .pk p { margin: 0; overflow-wrap: anywhere; }
`;

export class PackagesList {
  /** The last read, null until one is in or when it failed. */
  value: Packages | null = null;
  /** Whether the last read failed. */
  failed = false;
  ticks = new Map<string, boolean>();
  #ask: Ask;
  #update: () => void;
  #version = 0;

  constructor(ask: Ask, update: () => void) {
    this.#ask = ask;
    this.#update = update;
  }

  /** Reads the list, for the project `key` (every one ticked without), and starts the
   * ticks from it. */
  async read(key: string | null = null): Promise<void> {
    const mine = ++this.#version;
    const value = await this.latest(key);
    if (mine !== this.#version) return;
    this.value = value;
    this.failed = this.value === null;
    this.ticks = ticksOf(this.value);
    this.#update();
  }

  /** The list as `/api/packages` gives it now, for the project `key`, or null when the
   * read failed; it changes neither the read the page drew nor its ticks. */
  async latest(key: string | null = null): Promise<Packages | null> {
    let answer;
    try {
      answer = await this.#ask(key === null ? "api/packages" : `api/packages?key=${encodeURIComponent(key)}`);
    } catch {
      answer = { status: 0, data: null };
    }
    return answer.status === 200 ? parsePackages(answer.data) : null;
  }

  /** Drops a read that is out. */
  stop(): void {
    this.#version += 1;
  }

  /** Whether the list has rows to draw, leaving out `own`. */
  shown(own: ReadonlySet<string> = new Set()): boolean {
    return shownRows(this.value, own).length > 0;
  }

  /** Whether a tick differs from the read. */
  changed(): boolean {
    return ticksChanged(this.value, this.ticks);
  }

  #tick(name: string, event: Event): void {
    this.ticks = new Map(this.ticks).set(name, (event.target as HTMLInputElement).checked);
    this.#update();
  }

  /** The list, leaving out `own`; `edit` adds Edit's two lines. Nothing while there is
   * no package to list. */
  render({ own = new Set(), disabled = false, edit = false }:
      { own?: ReadonlySet<string>; disabled?: boolean; edit?: boolean } = {}) {
    if (this.failed) return html`<p class="dim" data-line="packages-failed">${NOT_READ}</p>`;
    const value = this.value;
    const rows = shownRows(value, own);
    if (value === null || rows.length === 0) return nothing;
    const off = disabled || !value.changeable;
    return html`<div class="pk" role="group" aria-labelledby="pk-head" data-part="packages"
        data-changeable=${value.changeable ? "true" : "false"}>
      <span class="pkh" id="pk-head">${TOLD_ABOUT}</span>
      <p class="dim">${TOLD_SAYS}</p>
      <ul>${rows.map((row) => html`<li><label class="pkg" data-package=${row.name}>
        <input type="checkbox" name=${`package-${row.name}`} ?disabled=${off}
          .checked=${live(this.ticks.get(row.name) !== false)} @change=${(event: Event) => this.#tick(row.name, event)}>
        <span class="pkn">${row.name}</span>
        <span class="pkw" data-line="words">${packageWords(row)}</span>
      </label></li>`)}</ul>
      ${value.note !== null ? html`<p class="dim" data-line="packages-note">${value.note}</p>` : nothing}
      ${edit ? html`<p class="dim" data-line="next-start">${NEXT_START}</p>
        <p class="dim" data-line="not-launched">${NOT_LAUNCHED}</p>` : nothing}
    </div>`;
  }
}
