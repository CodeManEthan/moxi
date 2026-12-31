// <moxi-sessions-window harness="..." session="..." agent="...">: one session's last
// turns, the block another module's page places with `place(host, "sessions", "window",
// attrs)`. `harness` and `session` name the session; `agent` names a Claude Code or Muse
// Code subagent under it. It reads them once, when it connects: a host that wants another
// session places a new block.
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
import { navigate } from "/m/ui/client.js";

import { BASE, VIEW } from "./styles.ts";
import { SessionView } from "./view.ts";
import { isHarness, routeOf, stateSaid, UNDER_PARENT } from "./views.ts";
import type { Ask, EntryView, StateSaid, Target } from "./views.ts";

const TAG = "moxi-sessions-window";
/** The event the block sends its page after a read that changes the transcript's state. */
export const STATE_EVENT = "moxi-window-state";

const STYLES = [BASE, VIEW, css`
  section:first-of-type { margin-top: 0; }
`];

export class SessionsWindow extends SessionView {
  static styles = STYLES;

  /** The sessions opened in the block before this one, the newest last. */
  #back: Target[] = [];
  #problem: string | null = null;
  /** The state last told the page. */
  #said: StateSaid | null = null;

  /** What each of the block's reads asks besides the session. */
  #asked(): Ask {
    return { withState: true };
  }

  connectedCallback(): void {
    super.connectedCallback();
    const harness = this.getAttribute("harness") ?? "";
    const session = this.getAttribute("session") ?? "";
    const agent = this.getAttribute("agent");
    this.#back = [];
    this.#said = null;
    if (!isHarness(harness) || session === "") {
      this.#problem = "This block names no session it can read: it needs a harness and a session id.";
      this.openSession(null);
    } else if (agent !== null && agent !== "" && !UNDER_PARENT.includes(harness)) {
      this.#problem = "Only a Claude Code or Muse Code subagent opens under its parent's session.";
      this.openSession(null);
    } else {
      this.#problem = null;
      this.openSession({ harness, session, agent: agent !== null && agent !== "" ? agent : null }, this.#asked());
    }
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
    if (now !== null) this.#back.push(now);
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
    if (last !== undefined) this.openSession(last, this.#asked());
  }

  render() {
    if (this.#problem !== null) {
      return html`<section data-part="window" data-state="refused"><p class="problem" data-line="refused">${this.#problem}</p></section>`;
    }
    const target = this.target;
    if (target === null) return nothing;
    if (this.sessionGone) return html`<p class="problem" data-line="gone">sessions is no longer installed.</p>`;
    const route = routeOf(target);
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
