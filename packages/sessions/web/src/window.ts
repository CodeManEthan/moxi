// <moxi-sessions-window harness="..." session="..." agent="..." at="..." kind="..."
// archived="...">: one session's last turns, the block another module's page places with
// `place(host, "sessions", "window", attrs)`. `harness` and `session` name the session;
// `agent` names a subagent of it: for Claude Code, Muse Code and Copilot CLI it opens under
// its session, and for every other harness, whose subagents are sessions of their own, it
// opens as the session (`subagentTarget`). `archived="true"` looks in archive folders too
// when no live folder has the session, for every read the block makes, and `Open in
// Sessions` then names `?archived=1` when the answer came from one. It reads them once,
// when it connects: a host that wants another session places a new block.
//
// With `at`, a moment in epoch seconds, it shows the records around it instead, counted as
// records: the record of the moment (of `kind`, `user`, `assistant`, `tool` or `result`,
// among several equally near) is marked with a border and a tint and the words `The moment
// you opened` for a screen reader, and the block scrolls to it once. `Show earlier` and
// `Show later` each read 60 more records on their side; at 480 a side with more to come
// says `Open in Sessions for the rest`. A refresh keeps what was asked and doesn't scroll.
//
// It draws the same view as sessions' page (`view.ts`), with a link that opens the page at
// the session's route. Selecting a subagent, or the parent session, opens it in the block
// itself, with "Back" to return to the session before.
//
// It reads with `with_state=1`, so a transcript that can't be shown is said in sessions'
// words, and after each read that changes the state it sends `moxi-window-state`, which
// bubbles out of the block, with `{state, line}` as its detail: `shown` with a null line,
// or `missing`, `offline` or `unreadable` with sessions' line.

import { css, html, nothing } from "lit";
import type { PropertyValues } from "lit";
import { navigate } from "/m/ui/client.js";

import { BASE, VIEW } from "./styles.ts";
import { SessionView } from "./view.ts";
import {
  askMore, isHarness, isMomentKind, momentSides, openRoute, REST_LINE, stateSaid, subagentTarget,
} from "./views.ts";
import type { Ask, EntryView, MomentKind, StateSaid, Target } from "./views.ts";
import type { WindowAnswer } from "./feed.ts";

const TAG = "moxi-sessions-window";
/** The event the block sends its page after a read that changes the transcript's state. */
export const STATE_EVENT = "moxi-window-state";

const STYLES = [BASE, VIEW, css`
  section:first-of-type { margin-top: 0; }
  li[data-here="true"] { padding-top: 4px; padding-bottom: 4px; padding-right: 4px; border: 1px solid var(--moxi-accent);
                         border-left: 3px solid var(--moxi-accent); border-radius: var(--moxi-radius);
                         background: var(--moxi-accent-soft); }
  .sr-only { position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px; overflow: hidden;
             clip: rect(0 0 0 0); white-space: nowrap; border: 0; }
`];

/** A session opened in the block, with what its reads ask. */
interface Opened {
  target: Target;
  ask: Ask;
}

/** `at` as the block reads it: epoch seconds, a number 0 or more; null when not given. */
function momentOf(text: string | null): number | null | undefined {
  if (text === null || text === "") return null;
  const at = Number(text);
  return Number.isFinite(at) && at >= 0 ? at : undefined;
}

export class SessionsWindow extends SessionView {
  static styles = STYLES;

  /** The sessions opened in the block before this one, the newest last. */
  #back: Opened[] = [];
  #problem: string | null = null;
  /** The state last told the page. */
  #said: StateSaid | null = null;
  /** The block has yet to scroll to the record of the moment. */
  #scroll = false;
  /** The block looks in archive folders too. */
  #archived = false;

  /** What each of the block's reads asks besides the session. */
  #asked(): Ask {
    return { withState: true, archived: this.#archived };
  }

  connectedCallback(): void {
    super.connectedCallback();
    const harness = this.getAttribute("harness") ?? "";
    const session = this.getAttribute("session") ?? "";
    const agent = this.getAttribute("agent");
    const at = momentOf(this.getAttribute("at"));
    const kind = this.getAttribute("kind");
    this.#back = [];
    this.#said = null;
    this.#scroll = false;
    this.#archived = this.getAttribute("archived") === "true";
    if (!isHarness(harness) || session === "") {
      this.#problem = "This block names no session it can read: it needs a harness and a session id.";
      this.openSession(null);
    } else if (at === undefined) {
      this.#problem = "This block's at is not a moment: it is a time in epoch seconds, a number 0 or more.";
      this.openSession(null);
    } else if (kind !== null && kind !== "" && !isMomentKind(kind)) {
      this.#problem = "This block's kind is not one of user, assistant, tool or result.";
      this.openSession(null);
    } else {
      this.#problem = null;
      const ask: Ask = this.#asked();
      if (at !== null) {
        ask.at = at;
        ask.kind = kind !== null && kind !== "" ? kind as MomentKind : null;
        this.#scroll = true;
      }
      this.openSession(agent !== null && agent !== "" ? subagentTarget(harness, session, agent)
        : { harness, session, agent: null }, ask);
    }
  }

  protected updated(changed: PropertyValues): void {
    super.updated(changed);
    if (!this.#scroll) return;
    const here = this.renderRoot.querySelector('li[data-here="true"]');
    if (here === null) {
      // The moment can't be shown, or the session opened without one: nothing to scroll to.
      if (this.windowFeed?.loading === false && this.windowFeed.reading === false) this.#scroll = false;
      return;
    }
    this.#scroll = false;
    here.scrollIntoView({ block: "center" });
  }

  protected momentLine(answer: WindowAnswer, side: "earlier" | "later") {
    const ask = this.ask;
    const target = this.target;
    if (typeof ask.at !== "number" || target === null) return null;
    const offers = momentSides(answer, ask)[side];
    if (offers === null) return null;
    if (offers === "rest") {
      const route = openRoute(target, answer);
      return html`<a href=${`/m/sessions/${route}`} data-action="rest" data-side=${side} @click=${(event: Event) => {
        event.preventDefault();
        navigate("sessions", route);
      }}>${REST_LINE}</a>`;
    }
    return html`<button type="button" data-action=${`show-${side}`} ?disabled=${this.windowFeed?.reading === true}
      @click=${() => this.askAgain(askMore(this.ask, side))}>${side === "earlier" ? "Show earlier" : "Show later"}</button>`;
  }

  protected loaded(): void {
    const feed = this.windowFeed;
    const now = feed !== null ? stateSaid(feed) : null;
    const last = this.#said;
    if (now === null || (last !== null && last.state === now.state && last.line === now.line)) return;
    this.#said = now;
    this.dispatchEvent(new CustomEvent<StateSaid>(STATE_EVENT, { detail: { ...now }, bubbles: true, composed: true }));
  }

  #go(target: Target): void {
    const now = this.target;
    if (now !== null) this.#back.push({ target: now, ask: this.ask });
    this.#scroll = false;
    this.openSession(target, this.#asked());
  }

  protected pick(entry: EntryView): void {
    if (entry.target !== null) this.#go(entry.target);
  }

  protected openParent(parent: Target): void {
    this.#go(parent);
  }

  #return(): void {
    const last = this.#back.pop();
    if (last !== undefined) this.openSession(last.target, last.ask);
  }

  render() {
    if (this.#problem !== null) {
      return html`<section data-part="window" data-state="refused"><p class="problem" data-line="refused">${this.#problem}</p></section>`;
    }
    const target = this.target;
    if (target === null) return nothing;
    if (this.sessionGone) return html`<p class="problem" data-line="gone">sessions is no longer installed.</p>`;
    const route = openRoute(target, this.windowFeed?.value ?? null);
    const actions = html`
      ${this.#back.length ? html`<button type="button" data-action="back" @click=${() => this.#return()}>Back</button>` : nothing}
      <a href=${`/m/sessions/${route}`} data-action="panel" @click=${(event: Event) => {
        event.preventDefault();
        navigate("sessions", route);
      }}>Open in Sessions</a>`;
    return this.renderSession(actions);
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, SessionsWindow);
