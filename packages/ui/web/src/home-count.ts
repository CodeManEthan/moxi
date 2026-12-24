// <moxi-ui-home-count>: the head of the desk's Home. The page's title, then the count
// line: how many sessions run, a button that says how many things need the user, the
// jobs, the failing words, and what could not be read. The button opens the counted
// items in place, under the line, grouped by sender, each with the amber diamond; a group
// of more than `GROUP_SHOWN` shows that many and `Show N more`. The list ends with the
// senders' `also` lines, set apart and never counted. The list is closed when the page
// opens and a second click closes it.
//
// The failing words of a component that opens are a button: a click sends
// `moxi-home-failing` with `{key}` and Home shows that component in the element's slot,
// under the line, with the property `showing` naming it. Words of one that doesn't open
// lead to its module's page.

import { css, html, LitElement, nothing } from "lit";
import type { PropertyValues } from "lit";
import { navigate } from "/m/ui/client.js";

import { needsWords, nothingAtAll, runningWords, shownItems, unreadWords } from "./home-count-model.ts";
import type { Count, CountGroup } from "./home-count-model.ts";
import type { RowItem } from "./home-model.ts";

const TAG = "moxi-ui-home-count";
/** The event the failing words of a component that opens send. */
export const FAILING = "moxi-home-failing";
/** A shell path that `navigate` opens in place: `/m/<module>/<route>`. */
const SHELL_PATH = /^\/m\/([a-z0-9]+(?:-[a-z0-9]+)*)\/([^?#]*)$/;

/** Follows a plain click on a link to a shell page in place, as the band does. */
function follow(event: MouseEvent): void {
  if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
  const href = (event.currentTarget as HTMLAnchorElement).getAttribute("href") ?? "";
  const found = SHELL_PATH.exec(href);
  if (found === null) return;
  event.preventDefault();
  navigate(found[1], found[2]);
}

export class UiHomeCount extends LitElement {
  static styles = css`
    :host { display: block; }
    * { box-sizing: border-box; }
    .hd { display: flex; align-items: baseline; flex-wrap: wrap; gap: 4px 18px; margin-bottom: 16px; }
    h1 { margin: 0; font-size: 24px; line-height: 1.2; font-weight: 600; }
    .cnt { display: flex; flex-wrap: wrap; gap: 2px 8px; color: var(--moxi-text-dim); font-size: 14px; }
    .cnt b { color: var(--moxi-text); font-weight: 600; }
    a { color: var(--moxi-accent); text-decoration: none; }
    a:hover { text-decoration: underline; }
    .cnt a { color: inherit; }
    .say { padding: 0; border: 0; background: none; color: var(--moxi-text); font: inherit; font-weight: 600;
           cursor: pointer; }
    .say:hover { text-decoration: underline; }
    .needs { display: inline-flex; gap: 7px; align-items: center; }
    .mk { width: 9px; height: 9px; flex: none; background: var(--moxi-state-yours);
          clip-path: polygon(50% 0, 100% 50%, 50% 100%, 0 50%); }
    .list { margin: 0 0 18px; }
    .group { margin: 0 0 12px; border: 1px solid var(--moxi-border-strong); border-radius: 10px;
             background: var(--moxi-bg-raised); overflow: clip; }
    .gh { display: flex; gap: 8px; align-items: baseline; padding: 8px 14px; color: var(--moxi-text-dim);
          font-size: 13px; }
    .gh a, .gh span.t { color: var(--moxi-text); font-weight: 600; }
    .item { display: grid; grid-template-columns: 12px 1fr auto; gap: 0 9px; align-items: baseline;
            padding: 10px 14px; border-top: 1px solid var(--moxi-border); font-size: 14px; }
    .item .mk { align-self: center; }
    .title { font-weight: 600; }
    .words { color: var(--moxi-text); }
    .detail { grid-column: 2 / -1; margin: 0; font-size: 13px; color: var(--moxi-text-dim); }
    .more { margin: 0; padding: 8px 14px; border: 0; border-top: 1px solid var(--moxi-border); width: 100%;
            background: none; color: var(--moxi-accent); font: inherit; font-size: 13px; text-align: left;
            cursor: pointer; }
    .also { margin: 0 0 6px; padding: 0 2px; font-size: 13px; }
    :focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: 2px; }
  `;

  static properties = {
    count: { attribute: false },
    showing: { attribute: false },
    expanded: { state: true },
    more: { state: true },
  };

  count: Count | null = null;
  /** The sender whose failing component Home shows in the slot; null for none. */
  showing: string | null = null;
  expanded = false;
  /** The groups opened past their first `GROUP_SHOWN`. */
  more = new Set<string>();

  protected willUpdate(changed: PropertyValues): void {
    // With nothing counted there is no button, so nothing to stand open.
    if (changed.has("count") && (this.count?.needs ?? 0) === 0) this.expanded = false;
  }

  render() {
    const count = this.count;
    if (count === null) return nothing;
    const dot = html`<span aria-hidden="true">·</span>`;
    const needs = needsWords(count.needs);
    const unread = unreadWords(count.unread);
    return html`<div class="hd"><h1>Home</h1><div class="cnt" data-testid="count">
        <span>${count.running > 0 ? html`<b>${count.running}</b> running` : runningWords(0)}</span>
        ${needs === "" ? nothing : html`${dot}<button type="button" class="say needs" aria-expanded=${this.expanded}
          aria-controls="needs" @click=${() => { this.expanded = !this.expanded; }}><span class="mk"></span>${needs}</button>`}
        ${count.jobs === "" ? nothing : html`${dot}<span>${count.jobs}</span>`}
        ${count.failing.map((fail) => html`${dot}${fail.opens
          ? html`<button type="button" class="say" aria-expanded=${this.showing === fail.key}
              @click=${() => this.#failing(fail.key)}>${fail.words}</button>`
          : fail.page === null ? html`<b>${fail.words}</b>`
          : html`<a href=${fail.page} @click=${follow}><b>${fail.words}</b></a>`}`)}
        ${unread === "" ? nothing : html`${dot}<a href="/m/ui/modules" @click=${follow}>${unread}</a>`}
        ${nothingAtAll(count) ? html`${dot}<span>Nothing needs you</span>` : nothing}
      </div></div>
      ${this.expanded && count.needs > 0 ? this.#list(count) : nothing}
      <slot></slot>`;
  }

  /** Asks Home to show or hide the failing component `key` under the line. */
  #failing(key: string): void {
    this.dispatchEvent(new CustomEvent(FAILING, { detail: { key } }));
  }

  #list(count: Count) {
    return html`<div class="list" id="needs" data-testid="needs">
      ${count.groups.map((group) => this.#group(group))}
      ${count.also.map((also) => html`<p class="also"><a href=${also.href} @click=${follow}>${also.text}</a></p>`)}
    </div>`;
  }

  #group(group: CountGroup) {
    const { items, left } = shownItems(group, this.more.has(group.key));
    return html`<section class="group" data-group=${group.key} aria-label=${group.title}>
      <div class="gh">${group.page === null ? html`<span class="t">${group.title}</span>`
        : html`<a href=${group.page} @click=${follow}>${group.title}</a>`}<span>${group.items.length}</span></div>
      ${items.map((item) => this.#item(item))}
      ${left === 0 ? nothing : html`<button type="button" class="more" @click=${() => {
        this.more = new Set([...this.more, group.key]);
      }}>Show ${left} more</button>`}
    </section>`;
  }

  #item(item: RowItem) {
    return html`<div class="item" data-item=${item.key}><span class="mk"></span>
      <span><span class="title">${item.title}</span> <span class="words">${item.words}</span></span>
      ${item.href === null ? html`<span></span>` : html`<a href=${item.href} @click=${follow}>Open</a>`}
      ${item.detail === null ? nothing : html`<p class="detail">${item.detail}</p>`}</div>`;
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, UiHomeCount);
