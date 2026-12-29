// The open right side panel: the count tiles over one feed, built with DOM calls and text
// nodes. `feed-model.ts` works out what it says. The Waiting on you tile is the needs
// list's; each right section adds its module's tile. Under the tiles, the filters All,
// Needs you and Live, then the lines. While the side's scroller is scrolled away from its
// top, new items wait behind an `N new` button instead of moving what is read; back at the
// top, or on the button, they come in. Each line opens its `href`; a shell path moves
// within the document as the band's links do. Nothing is answered or started here.

import { emptyWords, feedItems, filtered, foldLines, needsItems, waitingTile, arrivals } from "./feed-model.ts";
import type { Feed, FeedItem, Line, Tile } from "./feed-model.ts";
import type { Count } from "./home-count-model.ts";
import type { RowItem } from "./home-model.ts";
import { isFilter } from "./panel-model.ts";
import type { FeedFilter } from "./panel-model.ts";
import { times } from "./times.ts";

const SVG_NS = "http://www.w3.org/2000/svg";
/** A shell path: `/m/<module>/<route>`. */
const SHELL_PATH = /^\/m\/([a-z0-9]+(?:-[a-z0-9]+)*)\/([^?#]*)$/;
const FILTERS: ReadonlyArray<[FeedFilter, string]> = [["all", "All"], ["needs", "Needs you"], ["live", "Live"]];

function el<K extends keyof HTMLElementTagNameMap>(tag: K, text?: string, className?: string): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className !== undefined) node.className = className;
  return node;
}

/** The amber diamond of what waits on the user. */
export function diamond(): SVGElement {
  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("viewBox", "0 0 16 16");
  svg.setAttribute("aria-hidden", "true");
  svg.classList.add("moxi-panel-diamond");
  const path = document.createElementNS(SVG_NS, "path");
  path.setAttribute("d", "M8 1.5 14.5 8 8 14.5 1.5 8Z");
  svg.append(path);
  return svg;
}

/** A link to `href`, marked with its module and route when it is a shell path, so the
 * shell moves to it within the document. */
function linkTo(href: string, ...children: Array<Node | string>): HTMLAnchorElement {
  const link = el("a");
  link.href = href;
  const shell = SHELL_PATH.exec(href);
  if (shell !== null) {
    link.dataset.module = shell[1];
    link.dataset.route = shell[2];
  }
  link.append(...children);
  return link;
}

export interface FeedDeps {
  /** The element that scrolls the open side; null while the side is not drawn. */
  scroller(): HTMLElement | null;
  /** The filter changed, by a tab or a tile. */
  onFilter(filter: FeedFilter): void;
  now?(): number;
}

export class FeedView {
  readonly element = el("div", undefined, "moxi-feed");
  #tiles = el("div", undefined, "moxi-tiles");
  #tabs = el("div", undefined, "moxi-feed-filters");
  #fresh = el("button", undefined, "moxi-feed-new");
  #list = el("ul", undefined, "moxi-feed-list");
  #empty = el("p", undefined, "moxi-feed-empty");
  #also = el("div", undefined, "moxi-feed-also");
  #deps: FeedDeps;
  #filter: FeedFilter = "needs";
  #count: Count | null = null;
  #heard = false;
  #feeds: Array<{ order: number; feed: Feed }> = [];
  /** The items drawn, while new ones wait behind `N new`. */
  #shown: FeedItem[] = [];
  #unfolded = new Set<string>();
  #drawn = "";

  constructor(deps: FeedDeps) {
    this.#deps = deps;
    this.#tabs.setAttribute("role", "tablist");
    this.#tabs.setAttribute("aria-label", "Show");
    for (const [filter, words] of FILTERS) {
      const tab = el("button", words);
      tab.type = "button";
      tab.dataset.filter = filter;
      tab.setAttribute("role", "tab");
      tab.addEventListener("click", () => this.#pick(filter));
      this.#tabs.append(tab);
    }
    this.#fresh.type = "button";
    this.#fresh.hidden = true;
    this.#fresh.addEventListener("click", () => {
      this.#shown = this.#current();
      const scroller = this.#deps.scroller();
      if (scroller !== null) scroller.scrollTop = 0;
      this.#draw();
    });
    this.#list.setAttribute("aria-label", "Feed");
    this.element.append(this.#tiles, this.#tabs, this.#fresh, this.#list, this.#empty, this.#also);
    this.#draw();
  }

  get filter(): FeedFilter {
    return this.#filter;
  }

  /** Shows `filter`, as `panels.open` asks. */
  setFilter(filter: FeedFilter): void {
    if (filter === this.#filter) return;
    this.#filter = filter;
    this.#draw();
  }

  /** The needs list's count, and whether any sender has reported. */
  setNeeds(count: Count, heard: boolean): void {
    this.#count = count;
    this.#heard = heard;
    this.#draw();
  }

  /** Every right section's last feed, with its section's order. */
  setFeeds(feeds: Array<{ order: number; feed: Feed }>): void {
    this.#feeds = feeds;
    this.#take();
    this.#draw();
  }

  /** The tiles, the Waiting tile first. */
  tiles(): Tile[] {
    const waiting = waitingTile(this.#count ?? { running: 0, jobs: "", needs: 0, groups: [], failing: [], also: [], unread: [] },
                                this.#heard);
    const own = [...this.#feeds].sort((a, b) => a.order - b.order).flatMap(({ feed }) => (feed.tile === null ? [] : [feed.tile]));
    return [waiting, ...own];
  }

  /** Puts the focus on the filter shown, inside the side's scroller. */
  focus(): void {
    this.#tabs.querySelector<HTMLButtonElement>(`[data-filter="${this.#filter}"]`)?.focus();
  }

  /** The scroller moved: back at its top, what waited comes in. */
  scrolled(): void {
    const scroller = this.#deps.scroller();
    if (scroller === null || scroller.scrollTop > 0 || this.#fresh.hidden) return;
    this.#shown = this.#current();
    this.#draw();
  }

  #now(): number {
    return this.#deps.now?.() ?? Date.now();
  }

  #current(): FeedItem[] {
    return feedItems(this.#feeds.map(({ feed }) => feed), this.#now());
  }

  /** Takes the newest items in at once at the top; scrolled away, keeps what is drawn and
   * brings in only what changed in place. */
  #take(): void {
    const items = this.#current();
    const scroller = this.#deps.scroller();
    if (scroller === null || scroller.scrollTop <= 0 || this.#shown.length === 0) {
      this.#shown = items;
      return;
    }
    const now = new Map(items.map((item) => [item.key, item]));
    this.#shown = this.#shown.flatMap((item) => {
      const next = now.get(item.key);
      return next === undefined ? [] : [next];
    });
  }

  #pick(filter: FeedFilter): void {
    if (filter === this.#filter) return;
    this.#filter = filter;
    this.#draw();
    this.#deps.onFilter(filter);
  }

  #draw(): void {
    const tiles = this.tiles();
    const lines = this.#filter === "needs" ? null : foldLines(filtered(this.#shown, this.#filter), this.#unfolded);
    const needs = this.#count === null ? [] : needsItems(this.#count);
    const waiting = arrivals(this.#shown, filtered(this.#current(), this.#filter === "needs" ? "all" : this.#filter));
    const key = JSON.stringify([tiles, this.#filter, lines, needs, waiting.length, this.#count?.also ?? []]);
    if (key === this.#drawn) return;
    this.#drawn = key;
    const focused = this.element.contains(document.activeElement) ? document.activeElement : null;
    this.#tiles.replaceChildren(...tiles.map((tile) => this.#tile(tile)));
    for (const tab of this.#tabs.querySelectorAll<HTMLButtonElement>("button")) {
      const on = tab.dataset.filter === this.#filter;
      tab.setAttribute("aria-selected", String(on));
      tab.tabIndex = on ? 0 : -1;
    }
    this.#fresh.hidden = this.#filter === "needs" || waiting.length === 0;
    this.#fresh.textContent = `${waiting.length} new`;
    if (lines === null) {
      this.#list.replaceChildren(...needs.map((item) => this.#need(item)));
      this.#also.replaceChildren(...(this.#count?.also ?? []).map((also) => {
        const line = el("p");
        line.append(linkTo(also.href, also.text));
        return line;
      }));
    } else {
      this.#list.replaceChildren(...lines.map((line) => this.#line(line)));
      this.#also.replaceChildren();
    }
    const empty = (lines === null ? needs.length : lines.length) === 0;
    this.#empty.hidden = !empty;
    this.#empty.textContent = emptyWords(this.#filter);
    if (focused instanceof HTMLElement && !focused.isConnected) {
      // A redrawn tile or line takes its place's focus back, else the filter shown does.
      this.focus();
    }
  }

  #tile(tile: Tile): HTMLElement {
    const body: Array<Node | string> = [];
    const label = el("span", tile.label, "moxi-tile-label");
    const figure = el("span", tile.count === null ? "" : String(tile.count), "moxi-tile-figure");
    if (tile.waits) figure.dataset.waits = "";
    body.push(label, figure);
    if (tile.words !== "") body.push(el("span", tile.words, "moxi-tile-words"));
    let node: HTMLElement;
    if (isFilter(tile.opens)) {
      const button = el("button");
      button.type = "button";
      const opens = tile.opens;
      button.addEventListener("click", () => this.#pick(opens));
      button.append(...body);
      node = button;
    } else if (tile.opens !== "") {
      node = linkTo(tile.opens, ...body);
    } else {
      node = el("div");
      node.append(...body);
    }
    node.classList.add("moxi-tile");
    node.dataset.tile = tile.key;
    return node;
  }

  #need(item: RowItem): HTMLElement {
    const line = el("li", undefined, "moxi-feed-item");
    line.dataset.item = item.key;
    const body = item.href === null ? el("span") : linkTo(item.href);
    body.append(el("span", item.title, "moxi-feed-title"), " ", el("span", item.words, "moxi-feed-words"));
    line.append(diamond(), body);
    return line;
  }

  #line(line: Line): HTMLElement {
    const node = el("li", undefined, "moxi-feed-item");
    if (line.fold) {
      node.dataset.fold = line.key;
      const button = el("button");
      button.type = "button";
      button.setAttribute("aria-expanded", "false");
      button.append(el("span", times.clock(line.items[0].at), "moxi-feed-time"), el("span", line.words, "moxi-feed-title"));
      button.addEventListener("click", () => {
        this.#unfolded.add(line.key);
        this.#draw();
      });
      node.append(button);
      return node;
    }
    const { item } = line;
    node.dataset.item = item.key;
    node.dataset.kind = item.kind;
    const title = el("span", item.harness === null ? item.title : undefined, "moxi-feed-title");
    if (item.harness !== null) {
      // The mark sits in the title's line, beside the title.
      const chip = document.createElement("moxi-ui-harness");
      chip.setAttribute("name", item.harness);
      title.append(el("span", item.title, "moxi-feed-name"), chip);
    }
    const parts: Array<Node | string> = [el("span", times.clock(item.at), "moxi-feed-time"), title];
    if (item.words !== "") {
      if (item.harness === null) parts.push(" ");
      parts.push(el("span", item.words, "moxi-feed-words"));
    }
    if (item.href === null) node.append(...parts);
    else node.append(linkTo(item.href, ...parts));
    return node;
  }
}
