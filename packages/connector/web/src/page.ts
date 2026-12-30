// <moxi-connector-page route="...">: the connector's page, drawn with the kit's
// `kitStyles` in the page's column (`.moxi-page`). It is not announced yet: no module
// places it, so the shell shows nothing of it.
//
// Under the shell's top line: the title `Connector`, with the Door's state line as its
// summary (`words.ts`), read from `/api/door` when the page opens.

import { html, LitElement, nothing } from "lit";
import { api, kitStyles } from "/m/ui/client.js";

import { parseDoor, stateLine } from "./words.ts";
import type { Door } from "./words.ts";

const TAG = "moxi-connector-page";
export const TITLE = "Connector";

export class ConnectorPage extends LitElement {
  static styles = [kitStyles];

  static properties = {
    route: { type: String },
  };

  route = "";

  #door: Door | null = null;

  connectedCallback(): void {
    super.connectedCallback();
    void this.#read();
  }

  async #read(): Promise<void> {
    const answer = await api("connector", "api/door");
    this.#door = answer.status === 200 ? parseDoor(answer.data) : null;
    this.requestUpdate();
  }

  render() {
    const line = this.#door === null ? null : stateLine(this.#door);
    return html`<section class="moxi-page">
      <header class="moxi-header">
        <h1 class="moxi-title">${TITLE}</h1>
        ${line === null ? nothing : html`<p class="moxi-summary" data-line="state">${line.heavy
          ? html`<strong>${line.text}</strong>` : line.text}</p>`}
      </header>
    </section>`;
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, ConnectorPage);
