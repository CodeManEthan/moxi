// <moxi-usage-session-facts>: usage's facts for Home. It draws nothing; it reports, in a
// bubbling, composed `moxi-home-facts` event, what `homeFacts` makes of `/api/sessions`:
// by session claim, `<harness>/<session id>`, how full each recent session's context is.
// Home hands those facts to the row components that draw sessions.
//
// It reads `/api/sessions` when it is connected and every minute after while the document
// shows; nothing of another module's. While the document is hidden it reads nothing; it
// reads once when the document shows again. A read that fails, is refused or finds usage
// gone reports null; the next good read puts the facts back. It reports only when what it
// would say changed, and always once after its first read since it was connected.
//
// On the phone it reads nothing and reports nothing: usage's `/api/sessions` is not the
// gateway's.

import { api, gateway } from "/m/ui/client.js";

import { HOME_FACTS_EVENT, SessionFactsReads } from "./session-facts-model.ts";

const TAG = "moxi-usage-session-facts";

export class UsageSessionFacts extends HTMLElement {
  #reads: SessionFactsReads | null = null;
  #onVisibility = (): void => {
    if (document.visibilityState === "visible") void this.#reads?.start();
    else this.#reads?.pause();
  };

  connectedCallback(): void {
    if (this.shadowRoot === null) {
      // A constructed sheet, which the shell's content policy lets in where a <style>
      // element is refused: the element takes no room.
      const sheet = new CSSStyleSheet();
      sheet.replaceSync(":host { display: none; }");
      this.attachShadow({ mode: "open" }).adoptedStyleSheets = [sheet];
    }
    if (gateway()) return;
    const reads = new SessionFactsReads((path) => api("usage", path), (detail) => {
      if (this.#reads === reads) {
        this.dispatchEvent(new CustomEvent(HOME_FACTS_EVENT, { detail, bubbles: true, composed: true }));
      }
    });
    this.#reads = reads;
    document.addEventListener("visibilitychange", this.#onVisibility);
    if (document.visibilityState === "visible") void reads.start();
  }

  disconnectedCallback(): void {
    document.removeEventListener("visibilitychange", this.#onVisibility);
    this.#reads?.close();
    this.#reads = null;
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, UsageSessionFacts);
