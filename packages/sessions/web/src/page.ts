// <moxi-sessions-page route="...">: sessions' panel. Its route names what it shows:
//
// - `""`, the route the menu opens: the list of sessions (`<moxi-sessions-list>`,
//   `list-view.ts`), whose find field takes a session's id.
// - `<harness>/<session>`: one session's page (`<moxi-sessions-thread>`,
//   `thread-page.ts`), by the id its harness gave it (a Codex thread id, an OpenCode
//   `ses_...` id). An OpenCode child session and a Codex subagent thread are sessions of
//   their own, opened the same way.
// - `claude/<session>/<agent>`: one Claude Code subagent's transcript, read under its
//   parent's session: the parent's page, with the subagent in its reading pane.
//
// A route that names neither shows the list under a line saying so.
//
// A session opened from the list carries the list's query (its filters, find and depth)
// in its own address. It reads nothing from it: it hands it on to the subagent and parent
// routes it opens, and its link back goes to the list with it, so the link gives the list
// as it was left. A session opened with no query links to the plain list.

import { css, html, LitElement, nothing } from "lit";
import { gateway, installed } from "/m/ui/client.js";

import { AsksFeed } from "./asks-feed.ts";
import { ASKS_UNREAD } from "./asks.ts";
import type { RunningEntry } from "./running.ts";
import { BASE } from "./styles.ts";
import { parseRoute } from "./views.ts";
import "./acp.ts";
import "./list-view.ts";
import "./thread-page.ts";

const TAG = "moxi-sessions-page";

const STYLES = [BASE, css`
  :host([data-view="session"]) { font-size: 14px; line-height: 20px; }
  [data-line="waiting"][data-unread] { font-weight: 600; }
`];

export class SessionsPage extends LitElement {
  static styles = STYLES;

  static properties = {
    route: { type: String },
  };

  route = "";
  #asks: AsksFeed | null = null;
  #launches: readonly RunningEntry[] = [];
  #refreshTurns = (): void => this.#asks?.refresh();
  #reportLaunches = (launches: readonly RunningEntry[]): void => {
    this.#launches = launches;
    this.requestUpdate();
  };

  connectedCallback(): void {
    super.connectedCallback();
    if (!installed("turns")) return;
    this.#asks = new AsksFeed({ changed: () => this.requestUpdate(), desk: !gateway() });
    if (gateway()) this.#refreshTurns();
  }

  disconnectedCallback(): void {
    super.disconnectedCallback();
    this.#asks?.close();
    this.#asks = null;
    this.#launches = [];
  }

  protected willUpdate(): void {
    if (parseRoute(this.route).view === "session") this.setAttribute("data-view", "session");
    else this.removeAttribute("data-view");
  }

  render() {
    const route = parseRoute(this.route);
    const waiting = installed("turns")
      ? html`<moxi-sessions-waiting .cards=${this.#asks?.cards ?? []} .launches=${this.#launches}></moxi-sessions-waiting>`
      : nothing;
    if (gateway()) {
      // On a phone only turns' waiting list and live chat are drawn; every sessions
      // read behind the list and the stored transcript is desk-only. Where the page
      // names no session and the list has no card, a line says that no agent waits, or
      // that turns' read of the requests failed; before turns answers there is none.
      const chat = route.view === "session" && installed("turns")
        ? html`<moxi-sessions-chat .session=${route.target.session} .harness=${route.target.harness}></moxi-sessions-chat>`
        : nothing;
      const line = route.view === "session" ? null : this.#asks?.emptyLine ?? null;
      const waitingLine = line === null ? nothing
        : html`<p data-line="waiting" ?data-unread=${line === ASKS_UNREAD}>${line}</p>`;
      return html`${waiting}${waitingLine}${chat}`;
    }
    const asks = this.#asks?.rows ?? null;
    const sessions = this.#asks?.deskSessions ?? null;
    if (route.view !== "session") {
      return html`${waiting}<moxi-sessions-list .line=${route.view === "unknown" ? route.line : null}
        .askRows=${asks} .turnsRead=${sessions?.read ?? null}
        .refreshTurns=${this.#refreshTurns} .reportLaunches=${this.#reportLaunches}></moxi-sessions-list>`;
    }
    return html`${waiting}<moxi-sessions-thread .route=${this.route}
      .askRows=${asks} .turnsSessions=${sessions}
      .refreshTurns=${this.#refreshTurns} .reportLaunches=${this.#reportLaunches}></moxi-sessions-thread>`;
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, SessionsPage);
