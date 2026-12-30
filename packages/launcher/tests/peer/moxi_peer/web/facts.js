// <moxi-peer-facts>: peer's facts about sessions on Home. It reports nothing until the page
// sends a `peer-facts` event on the window; then it reports that event's detail as its
// facts, each time one comes.

const TAG = "moxi-peer-facts";

if (!customElements.get(TAG)) {
  customElements.define(TAG, class extends HTMLElement {
    #heard = (event) => this.#report(event.detail);

    connectedCallback() {
      window.addEventListener("peer-facts", this.#heard);
      this.#report(null);
    }

    disconnectedCallback() {
      window.removeEventListener("peer-facts", this.#heard);
    }

    #report(detail) {
      this.dispatchEvent(new CustomEvent("moxi-home-facts", { detail, bubbles: true, composed: true }));
    }
  });
}
