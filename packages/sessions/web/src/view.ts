// The one session view sessions' page and its window block both draw: the header, the
// last turns oldest first, "Earlier" to page back, and the session's subagents.
//
// It reads `/api/window` and `/api/subagents` when a session is opened, when its tab is
// shown again, and on "Refresh": sessions keeps no process that could push a session's
// changes. A refresh keeps the earlier pages read while the newest window still starts
// where it did, and drops them once a new turn has moved it.
//
// Each message's text is cut at 2,000 characters, with a button that shows the rest the
// page server sent, and a line when the server itself cut the text at 64 KiB. A refusal
// (a session the page server can't find or read, a `before` it can't use) shows its
// reason. A tool result that failed and a message its harness wrote for a failed request
// each start with a word that says so, in the heavier weight.
//
// Only sessions' page reads an older session, one that only a folder kept for older
// sessions holds (`asksOlder`, `OlderAsk`): when its first read of the turns is refused it
// asks once more with `archived` set in its `Ask`, and once that answers every later read
// of the opening carries it through the `Ask`. The window block and every other place ask as always.
//
// Read around a moment (`Ask.at`), the records are counted, not turned: the record of the
// moment carries `data-here` and the words `The moment you opened` for a screen reader, and
// what each side offers past the records is the component's (`momentLine`).
//
// What selecting a subagent or the parent session does is the component's: the page
// navigates to its route, the block opens it in place. The page also draws its own header
// over the turns, so the turns and the subagents are each a part it can place.

import { html, LitElement, nothing } from "lit";
import { repeat } from "lit/directives/repeat.js";
import { api, times } from "/m/ui/client.js";

import { Feed, failureWhy, parseListing, parseWindow, refusedText } from "./feed.ts";
import type { Listing, Row, WindowAnswer } from "./feed.ts";
import {
  HERE_LINE, headerFields, headingOf, keepEarlier, listingView, OlderAsk, pages, parentOf, routeOf, subagentsPath,
  textView, unknownLine, windowPath, windowView,
} from "./views.ts";
import type { Ask, EntryView, Field, Item, Pages, Target } from "./views.ts";

export abstract class SessionView extends LitElement {
  #target: Target | null = null;
  #ask: Ask = {};
  #window: Feed<WindowAnswer> | null = null;
  #listing: Feed<Listing> | null = null;
  /** The opening's ask for an older session; null where the view never asks for one. */
  #older: OlderAsk | null = null;
  /** The newest window the earlier pages were read before. */
  #latest: WindowAnswer | null = null;
  /** Pages read by "Earlier", oldest first. */
  #earlier: WindowAnswer[] = [];
  #paging = false;
  #pagingLine: string | null = null;
  /** The keys of the messages shown whole. */
  #expanded = new Set<string>();
  #shown = (): void => {
    if (document.visibilityState === "visible") this.refreshSession();
  };

  /** Opens a subagent the listing offers. */
  protected abstract pick(entry: EntryView): void;
  /** Opens the session this one is a subagent or child of. */
  protected abstract openParent(parent: Target): void;

  connectedCallback(): void {
    super.connectedCallback();
    document.addEventListener("visibilitychange", this.#shown);
  }

  disconnectedCallback(): void {
    super.disconnectedCallback();
    this.#close();
    document.removeEventListener("visibilitychange", this.#shown);
  }

  protected get target(): Target | null {
    return this.#target;
  }

  /** Whether this view reads a session that only a folder kept for older sessions holds:
   * sessions' own page does, the window block never. */
  protected get asksOlder(): boolean {
    return false;
  }

  /** Whether the open session's reads carry `archived`: it was opened with it, or the
   * page's ask once more found it among the older sessions. */
  protected get isOlder(): boolean {
    return this.#ask.archived === true;
  }

  /** The open session was found among the older ones: the reads made without the key are
   * made again with it. The turns' own read already answered. */
  protected olderFound(): void {
    void this.#listing?.refresh();
    this.requestUpdate();
  }

  /** What the open session's reads ask besides the session. */
  protected get ask(): Ask {
    return this.#ask;
  }

  /** Shows `target`, read afresh with what `ask` asks (`archived` among it, which each
   * read of the window and the subagents then sends); null shows none. Where the view
   * asks for older sessions (`asksOlder`), an opening without `archived` asks once more
   * with it when its turns are refused; one with it is an older session from the start,
   * as the page's pane is under an older session's page. */
  protected openSession(target: Target | null, ask: Ask = {}): void {
    this.#close();
    this.#target = target;
    this.#ask = { ...ask };
    this.#older = null;
    if (target !== null && this.asksOlder) {
      // A later opening's reads are not this one's: a find that comes late changes nothing.
      const older: OlderAsk = new OlderAsk(() => {
        if (this.#older !== older) return;
        this.#ask = { ...this.#ask, archived: true };
        this.olderFound();
      }, { kept: ask.archived === true });
      this.#older = older;
    }
    this.#latest = null;
    this.#earlier = [];
    this.#pagingLine = null;
    this.#expanded = new Set();
    if (target !== null) {
      const older = this.#older;
      const send = (asked: Ask) => api("sessions", windowPath(target, null, asked));
      this.#window = new Feed<WindowAnswer>(() => (older !== null ? older.read(this.#ask, send) : send(this.#ask)),
                                            parseWindow, () => this.#windowRead());
      // A Claude Code subagent's listing would be its parent's; it lists none of its own.
      if (target.agent === null) {
        this.#listing = new Feed<Listing>(() => api("sessions", subagentsPath(target, this.#ask)), parseListing,
                                          () => this.requestUpdate());
      }
      this.refreshSession();
    }
    this.requestUpdate();
  }

  /** A press on `Refresh`: an opening of its own, which may ask once more for an older
   * session; then the session's routes are read again. */
  protected refreshByHand(): void {
    this.#older?.again();
    this.refreshSession();
  }

  /** Reads the open session's records again with `ask` in place of what was asked; the
  * records read so far stay drawn until the new ones come. An older session's reads keep
  * `archived`. */
  protected askAgain(ask: Ask): void {
    if (this.#target === null) return;
    this.#ask = this.isOlder ? { ...ask, archived: true } : { ...ask };
    void this.#window?.refresh();
  }

  /** Reads the session's routes again. */
  protected refreshSession(): void {
    void this.#window?.refresh();
    void this.#listing?.refresh();
  }

  #close(): void {
    this.#window?.close();
    this.#listing?.close();
    this.#window = this.#listing = null;
  }

  #windowRead(): void {
    const value = this.#window?.value ?? null;
    if (value !== null && value !== this.#latest) {
      if (!keepEarlier(this.#latest, value)) {
        this.#earlier = [];
        this.#pagingLine = null;
      }
      this.#latest = value;
    }
    this.loaded();
    this.requestUpdate();
  }

  /** Called once the window or an earlier page has been read. */
  protected loaded(): void {}

  async #readEarlier(before: string): Promise<void> {
    const target = this.#target;
    const window = this.#window;
    if (target === null || this.#paging) return;
    this.#paging = true;
    this.#pagingLine = null;
    this.requestUpdate();
    try {
      const answer = await api("sessions", windowPath(target, before, this.#ask));
      if (this.#window !== window) return;
      const value = answer.status === 200 ? parseWindow(answer.data) : null;
      if (value !== null) {
        this.#earlier = [value, ...this.#earlier];
        this.loaded();
      }
      else if (answer.status === 422) this.#pagingLine = refusedText(answer.data) ?? "sessions' page server refused the read";
      else this.#pagingLine = failureWhy(answer.status, answer.data);
    } finally {
      this.#paging = false;
      this.requestUpdate();
    }
  }

  /** Reads the page of records before those read so far, as `Earlier turns` does; false
   * when there is none, a read is already under way, or the read brought nothing. */
  protected async readEarlier(): Promise<boolean> {
    const answer = this.#window?.value ?? null;
    if (answer === null || this.#paging) return false;
    const shown = pages(answer, this.#earlier);
    if (!shown.hasEarlier || shown.before === null) return false;
    const count = this.#earlier.length;
    await this.#readEarlier(shown.before);
    return this.#earlier.length > count;
  }

  #toggle(key: string): void {
    if (this.#expanded.has(key)) this.#expanded.delete(key);
    else this.#expanded.add(key);
    this.requestUpdate();
  }

  // -- rendering ---------------------------------------------------------------------------

  /** The read of the open session's turns; null when no session is open. */
  protected get windowFeed(): Feed<WindowAnswer> | null {
    return this.#window;
  }

  /** The open session's subagents as last listed; null before they are, or when they
   * could not be. */
  protected get listed(): Listing | null {
    return this.#listing?.value ?? null;
  }

  /** Whether the page server refused the last read of the open session's subagents. */
  protected get listingRefused(): boolean {
    return this.#listing !== null && this.#listing.refused !== null;
  }

  /** The records read so far, oldest first: the earlier pages' and the newest window's. */
  protected get loadedRows(): Row[] {
    const latest = this.#window?.value ?? null;
    return latest !== null ? [...this.#earlier, latest].flatMap((answer) => answer.records) : [];
  }

  /** Whether sessions went away while the view was open. */
  protected get sessionGone(): boolean {
    return this.#window?.gone === true || this.#listing?.gone === true;
  }

  /** The view of the open session, with `actions` beside Refresh. */
  protected renderSession(actions: unknown = nothing) {
    const target = this.#target;
    const feed = this.#window;
    if (target === null || feed === null) return nothing;
    const view = windowView(feed);
    if (view.state === "gone") return html`<p class="problem" data-line="gone">sessions is no longer installed.</p>`;
    const answer = view.answer;
    return html`<section data-part="window" data-state=${view.state}>
      <div class="bar">
        <h2>${headingOf(answer, target)}</h2>
        ${actions}
        <button type="button" data-action="refresh" ?disabled=${feed.reading} @click=${() => this.refreshByHand()}>Refresh</button>
      </div>
      ${view.state === "loading" ? html`<div class="placeholder"></div>` : nothing}
      ${view.line !== null ? html`<p class="problem" data-line=${view.state} role="status">${view.line}</p>` : nothing}
      ${answer !== null ? this.renderTurns(target, answer) : nothing}
    </section>
    ${this.renderSubagents()}`;
  }

  /** What is drawn past the records on `side` of a read around a moment; null draws
   * nothing. */
  protected momentLine(_answer: WindowAnswer, _side: "earlier" | "later"): unknown {
    return null;
  }

  /** The line drawn where the turns reach the session's start, in place of the view's own;
   * null keeps the view's own. */
  protected startLine(_target: Target): string | null {
    return null;
  }

  /** The header's facts as `fields` (none when null), the link to the parent session, what a
   * stored cloud copy lacks, "Earlier" and the records. */
  protected renderTurns(target: Target, answer: WindowAnswer, fields: Field[] | null = headerFields(answer, times)) {
    const parent = parentOf(answer, target);
    const shown = pages(answer, this.#earlier);
    const start = shown.startLine !== null ? this.startLine(target) ?? shown.startLine : null;
    const earlierLine = this.momentLine(answer, "earlier");
    const laterLine = this.momentLine(answer, "later");
    const parentLink = (field: Field) => parent !== null && field.value === parent.session
      ? html`<a href=${`/m/sessions/${routeOf(parent)}`} data-action="parent-link" @click=${(event: MouseEvent) => {
          if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
          event.preventDefault();
          this.openParent(parent);
        }}><code>${field.value}</code></a>`
      : field.code ? html`<code>${field.value}</code>` : field.value;
    return html`${fields !== null ? html`<dl data-part="header">${fields.map((field) => html`
        <dt>${field.label}</dt><dd data-field=${field.name}>${field.name === "parent" ? parentLink(field) : field.code ? html`<code>${field.value}</code>` : field.value}</dd>`)}</dl>`
        : nothing}
      ${parent !== null ? html`<p><button type="button" class="link" data-action="parent"
        @click=${() => this.openParent(parent)}>Open the parent session</button></p>` : nothing}
      ${(answer.lacks ?? []).map((line) => html`<p class="dim" data-line="lacks">${line}</p>`)}
      <div class="bar" data-part="earlier">
        ${shown.hasEarlier && shown.before !== null ? html`<button type="button" data-action="earlier"
          ?disabled=${this.#paging} @click=${() => void this.#readEarlier(shown.before as string)}>Earlier turns</button>` : nothing}
        ${earlierLine ?? nothing}
        ${start !== null ? html`<span class="dim" data-line="start">${start}</span>` : nothing}
        ${shown.limitLine !== null ? html`<span class="warn" data-line="limit">${shown.limitLine}</span>` : nothing}
        ${this.#pagingLine !== null ? html`<span class="problem" data-line="earlier" role="status">${this.#pagingLine}</span>` : nothing}
      </div>
      ${shown.items.length ? this.renderRecords(shown, [...this.#earlier, answer].flatMap((page) => page.records))
        : html`<p class="dim" data-line="no-records">No records in these turns.</p>`}
      ${laterLine !== null ? html`<div class="bar" data-part="later">${laterLine}</div>` : nothing}`;
  }

  /** The records of `shown`, read as `rows` (one per item), oldest first. */
  protected renderRecords(shown: Pages, _rows: readonly Row[]): unknown {
    const here = shown.here !== null ? shown.items[shown.here]?.key ?? null : null;
    return html`<ol data-part="records" aria-label="Records, oldest first">
      ${repeat(shown.items, (item) => item.key, (item) => this.renderItem(item, null, item.key === here))}</ol>`;
  }

  /** A record's word for what went wrong, in the heavier weight, before its line. */
  #word(word: string | null) {
    return word !== null ? html`<strong class="word" data-line="word">${word}</strong> ` : nothing;
  }

  /** One record, drawn as its own line; `label` in place of its own for a message. `here`
   * marks it as the record of the moment. */
  protected renderItem(item: Item, label: string | null = null, here = false) {
    const unknown = unknownLine(item.unknown) ?? nothing;
    const marked = here ? "true" : nothing;
    const said = here ? html`<span class="sr-only" data-line="here">${HERE_LINE}</span>` : nothing;
    switch (item.type) {
      case "message": {
        const open = this.#expanded.has(item.key);
        const text = textView(item.row, open);
        return html`<li class="msg" data-kind="message" data-key=${item.key} data-role=${item.role}
          data-reasoning=${item.reasoning ? "true" : "false"} data-here=${marked} title=${unknown}>
          ${said}<div class="who">${this.#word(item.word)}<span>${label ?? item.label}</span>${item.tags.map((tag) => html`<span class="tag">${tag}</span>`)}</div>
          ${text.shown !== null ? html`<p class="text" data-line="text">${text.shown}</p>`
            : html`<p class="dim" data-line="text">(hidden)</p>`}
          ${text.long ? html`<p><button type="button" class="link" data-action="expand" aria-expanded=${open ? "true" : "false"}
            @click=${() => this.#toggle(item.key)}>${open ? "Show less" : `Show ${text.rest.toLocaleString("en-US")} more characters`}</button></p>` : nothing}
          ${text.sentLine !== null ? html`<p class="warn" data-line="sent">${text.sentLine}</p>` : nothing}
        </li>`;
      }
      case "call":
        return html`<li class="line call" data-kind="tool_call" data-here=${marked} title=${unknown}>${said}<code>${item.line}</code></li>`;
      case "result":
        return html`<li class="line result" data-kind="tool_result" data-error=${item.error ? "true" : "false"}
          data-here=${marked} title=${unknown}>${said}${this.#word(item.word)}${item.line}</li>`;
      case "rule":
        return html`<li class="rule" data-kind="marker" data-marker=${item.marker} data-here=${marked} title=${unknown}>${said}<span>${this.#word(item.word)}${item.line}</span></li>`;
      case "request":
        return html`<li class="line request" data-kind="request" data-here=${marked} title=${unknown}>${said}${item.line}</li>`;
      default:
        return html`<li class="line note" data-kind="note" data-here=${marked} title=${unknown}>${said}${item.line}</li>`;
    }
  }

  /** The session's subagents, each a button that opens it. */
  protected renderSubagents() {
    const feed = this.#listing;
    if (feed === null) return nothing;
    const view = listingView(feed);
    if (view.state === "gone") return nothing;
    const tone = view.state === "none" || view.state === "listed" ? "dim" : "problem";
    return html`<section data-part="subagents" data-state=${view.state}>
      <h2>Subagents</h2>
      ${view.state === "loading" ? html`<div class="placeholder"></div>` : nothing}
      ${view.line !== null ? html`<p class=${tone} data-line=${view.state}>${view.line}</p>` : nothing}
      ${view.parts.length ? html`<ul aria-label="Parts that could not be read">${view.parts.map((part) =>
        html`<li class="problem" data-line="part">${part}</li>`)}</ul>` : nothing}
      ${view.entries.length ? html`<ul aria-label="Subagents">${view.entries.map((entry) => html`
        <li class="entry" data-agent=${entry.agentId}>
          <div class="first">
            <button type="button" class="link" data-action="subagent" @click=${() => this.pick(entry)}>${entry.type}</button>
            <code class="dim">${entry.agentId}</code>
            ${entry.size !== null ? html`<span class="dim">${entry.size}</span>` : nothing}
          </div>
          ${entry.description !== null ? html`<p data-line="description">${entry.description}</p>` : nothing}
        </li>`)}</ul>` : nothing}
    </section>`;
  }
}
