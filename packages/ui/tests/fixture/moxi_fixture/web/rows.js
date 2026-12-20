// The fixture's rows for the shell's Home. A row reports nothing until a test tells it
// what to report, with a `moxi-fixture-row` event on the window whose detail is
// `{row, report}`: `row` is the component's name and `report` the detail it passes on in
// its `moxi-home-row` event. A report set in `window.moxiFixtureRows[<name>]` before the
// row is placed is its first. What it draws in its own shadow root shows whether Home set
// the attribute `open`, and holds a button, `Act on <name>`, to take the focus. Taken out
// of the document and put back, as Home does when its row moves, it keeps its shadow root
// and reports nothing again. The `facts` Home hands it are drawn, as JSON with sorted
// keys, in an element of their own, which is empty until Home hands any.

const sheet = new CSSStyleSheet();
sheet.replaceSync(`
  :host { display: block; }
  p { margin: 0; padding: 7px 0; color: var(--moxi-accent); font-family: var(--moxi-font-sans); }
`);

/** `value` as JSON with each object's keys sorted. */
function sorted(value) {
  if (Array.isArray(value)) return `[${value.map(sorted).join(",")}]`;
  if (typeof value === "object" && value !== null) {
    return `{${Object.keys(value).sort().map((key) => `${JSON.stringify(key)}:${sorted(value[key])}`).join(",")}}`;
  }
  return JSON.stringify(value);
}

export function defineRow(name) {
  const tag = `moxi-fixture-${name}`;
  if (customElements.get(tag)) return;
  customElements.define(tag, class extends HTMLElement {
    static observedAttributes = ["open"];

    connectedCallback() {
      if (this.shadowRoot === null) {
        const root = this.attachShadow({ mode: "open" });
        root.adoptedStyleSheets = [sheet];
        this.text = document.createElement("p");
        this.text.dataset.testid = "inside";
        const act = document.createElement("button");
        act.type = "button";
        act.textContent = `Act on ${name}`;
        this.said = document.createElement("span");
        this.said.dataset.testid = "facts";
        root.append(this.text, act, this.said);
        this.draw();
        this.told = (event) => {
          if (event.detail?.row === name) this.report(event.detail.report);
        };
        const first = window.moxiFixtureRows?.[name];
        if (first !== undefined) this.report(first);
      }
      window.addEventListener("moxi-fixture-row", this.told);
    }

    disconnectedCallback() {
      window.removeEventListener("moxi-fixture-row", this.told);
    }

    get facts() {
      return this.handed;
    }

    set facts(value) {
      this.handed = value;
      this.handedTimes = (this.handedTimes ?? 0) + 1;
      if (this.said) this.said.textContent = sorted(value);
    }

    attributeChangedCallback() {
      this.draw();
    }

    draw() {
      if (this.text) this.text.textContent = this.hasAttribute("open") ? `Inside ${name}, opened` : `Inside ${name}`;
    }

    report(detail) {
      this.dispatchEvent(new CustomEvent("moxi-home-row", { detail, bubbles: true, composed: true }));
    }
  });
}
