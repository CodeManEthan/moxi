// <moxi-sessions-pane>: a subagent's transcript in a session's page's reading pane. It
// draws the one session view the window block draws (`view.ts`): its heading and facts,
// its last turns, `Earlier` and its subagents, with `Close` beside `Refresh`. A Claude
// Code subagent reads under its parent session; a subagent the harness keeps as a session
// of its own (a Codex thread, an OpenCode child) reads as that session, with a link to its
// own page.
//
// The page sets `opened`, what the pane reads, `older`, that its reads carry the older
// sessions' key because the page behind it is an older session's, and `onClose`, which
// closes the pane; the
// parent session's button closes it too, since the parent is the page behind it.
// Selecting one of its own subagents opens that one's page.

import { css, html, nothing } from "lit";
import { navigate } from "/m/ui/client.js";

import { BASE, VIEW } from "./styles.ts";
import { SessionView } from "./view.ts";
import { routeOf } from "./views.ts";
import type { EntryView, Target } from "./views.ts";

const TAG = "moxi-sessions-pane";

export const CLOSE = "Close";
export const OPEN_ITS_PAGE = "Open its page";

const STYLES = [BASE, VIEW, css`
  :host { display: block; }
  section:first-of-type { margin-top: 0; }
`];

export class SessionPane extends SessionView {
  static styles = STYLES;

  static properties = {
    opened: { attribute: false },
    older: { attribute: false },
    onClose: { attribute: false },
  };

  opened: Target | null = null;
  older = false;
  onClose: () => void = () => {};
  #shows: string | null = null;

  protected willUpdate(): void {
    const route = this.opened !== null ? `${routeOf(this.opened)}${this.older ? " older" : ""}` : null;
    if (route === this.#shows) return;
    this.#shows = route;
    this.openSession(this.opened, { archived: this.older });
  }

  protected pick(entry: EntryView): void {
    navigate("sessions", entry.route + location.search);
  }

  protected openParent(_parent: Target): void {
    this.onClose();
  }

  render() {
    const target = this.target;
    if (target === null) return nothing;
    const own = target.agent === null ? routeOf(target) : null;
    return this.renderSession(html`
      ${own !== null ? html`<a href=${`/m/sessions/${own}`} data-action="own-page" @click=${(event: MouseEvent) => {
        if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        navigate("sessions", own + location.search);
      }}>${OPEN_ITS_PAGE}</a>` : nothing}
      <button type="button" data-action="close-pane" @click=${() => this.onClose()}>${CLOSE}</button>`);
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, SessionPane);
