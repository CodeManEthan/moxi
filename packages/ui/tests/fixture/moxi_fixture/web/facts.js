// The fixture's facts components for the shell's Home. A facts component reports nothing
// until a test tells it what to report, with a `moxi-fixture-facts` event on the window
// whose detail is `{facts, report}`: `facts` is the component's name and `report` the
// detail it passes on in its `moxi-home-facts` event. It draws nothing.

export function defineFacts(name) {
  const tag = `moxi-fixture-${name}`;
  if (customElements.get(tag)) return;
  customElements.define(tag, class extends HTMLElement {
    connectedCallback() {
      this.told ??= (event) => {
        if (event.detail?.facts !== name) return;
        this.dispatchEvent(new CustomEvent("moxi-home-facts", { detail: event.detail.report, bubbles: true, composed: true }));
      };
      window.addEventListener("moxi-fixture-facts", this.told);
    }

    disconnectedCallback() {
      window.removeEventListener("moxi-fixture-facts", this.told);
    }
  });
}
