// <moxi-comms-session-facts>: comms' facts for Home. It draws nothing; it reports, in a
// bubbling, composed `moxi-home-facts` event, which names wait on the operator's reply
// (`sessionFacts`, `session-facts-model.ts`), keyed `@<name>`, from `/api/mail-state`.
// Home hands those facts to the row components that draw sessions, which say `waiting on
// you` for a session started by that name.
//
// It reads the route when it is connected, when the document is shown again, and every
// 30 s while the document is visible. A read that fails keeps the last report; an answer
// in error, or a route that answers 404, reports null. It reports only when what it would
// say changed.
//
// On the phone it reads nothing and reports nothing: the route is not the gateway's.

import { api, gateway } from "/m/ui/client.js";

import { parseOwed } from "./mail-model.ts";
import { HOME_FACTS_EVENT, sessionFacts } from "./session-facts-model.ts";

const TAG = "moxi-comms-session-facts";
/** How often the asks are read while the document is visible. */
const READ_MS = 30_000;

export class CommsSessionFacts extends HTMLElement {
  #timer: ReturnType<typeof setInterval> | undefined;
  #reading = false;
  /** The last report, as JSON; undefined before the first since connecting. */
  #said: string | undefined = undefined;
  #shown = (): void => {
    if (document.visibilityState === "visible") void this.#read();
  };

  connectedCallback(): void {
    if (this.shadowRoot === null) {
      // A constructed sheet, which the shell's content policy lets in where a <style>
      // element is refused: the element takes no room.
      const sheet = new CSSStyleSheet();
      sheet.replaceSync(":host { display: none; }");
      this.attachShadow({ mode: "open" }).adoptedStyleSheets = [sheet];
    }
    this.#said = undefined;
    if (gateway()) return;
    document.addEventListener("visibilitychange", this.#shown);
    this.#timer = setInterval(this.#shown, READ_MS);
    void this.#read();
  }

  disconnectedCallback(): void {
    document.removeEventListener("visibilitychange", this.#shown);
    clearInterval(this.#timer);
  }

  async #read(): Promise<void> {
    if (this.#reading) return;
    this.#reading = true;
    try {
      let answer;
      try {
        answer = await api("comms", "api/mail-state");
      } catch {
        return;
      }
      if (!this.isConnected) return;
      if (answer.status === 404) {
        this.#report(null);
        return;
      }
      if (answer.status !== 200) return;
      this.#report(sessionFacts(parseOwed(answer.data)));
    } finally {
      this.#reading = false;
    }
  }

  #report(detail: ReturnType<typeof sessionFacts>): void {
    const said = JSON.stringify(detail);
    if (said === this.#said) return;
    this.#said = said;
    this.dispatchEvent(new CustomEvent(HOME_FACTS_EVENT, { detail, bubbles: true, composed: true }));
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, CommsSessionFacts);

declare global {
  interface HTMLElementTagNameMap {
    [TAG]: CommsSessionFacts;
  }
}
