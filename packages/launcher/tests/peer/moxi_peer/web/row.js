// <moxi-peer-row>: peer's row on Home. It reports `quiet`, needing nothing, each time it is
// connected, until the page sends a `peer-row` event on the window; then it reports that
// event's detail, each time one comes: a test hands Home figures and items that name a
// harness this way.

const TAG = "moxi-peer-row";
const QUIET = { parts: [{ text: "quiet" }], needs: 0 };

if (!customElements.get(TAG)) {
  customElements.define(TAG, class extends HTMLElement {
    #said = QUIET;
    #heard = (event) => {
      this.#said = event.detail ?? QUIET;
      this.#report();
    };

    connectedCallback() {
      if (this.shadowRoot === null) this.attachShadow({ mode: "open" });
      window.addEventListener("peer-row", this.#heard);
      this.#report();
    }

    disconnectedCallback() {
      window.removeEventListener("peer-row", this.#heard);
    }

    #report() {
      this.dispatchEvent(new CustomEvent("moxi-home-row", { detail: this.#said, bubbles: true, composed: true }));
    }
  });
}
