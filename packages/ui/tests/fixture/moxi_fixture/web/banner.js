// The fixture's second home block, <moxi-fixture-banner>: one line while its read is out,
// then, once the fixture's summary answers, the count drawn taller than any screen, so a
// test that holds the read sees a block grow when its data comes.
import { api } from "/m/ui/client.js";

const sheet = new CSSStyleSheet();
sheet.replaceSync(`
  * { box-sizing: border-box; }
  :host { display: block; }
  p { margin: 0; font-family: var(--moxi-font-sans); color: var(--moxi-text); }
  p[data-tall] { min-height: calc(100vh + 200px); }
`);

class FixtureBanner extends HTMLElement {
  async connectedCallback() {
    if (this.shadowRoot !== null) return;
    const root = this.attachShadow({ mode: "open" });
    root.adoptedStyleSheets = [sheet];
    const text = document.createElement("p");
    text.dataset.testid = "banner";
    text.textContent = "Banner: …";
    root.append(text);
    let answer;
    try {
      answer = await api("fixture", "api/summary");
    } catch {
      answer = { status: 0, data: null };
    }
    if (answer.status !== 200) {
      text.textContent = "Banner: no summary";
      return;
    }
    text.dataset.tall = "";
    text.textContent = `Banner: ${answer.data.count}`;
  }
}

if (!customElements.get("moxi-fixture-banner")) customElements.define("moxi-fixture-banner", FixtureBanner);
