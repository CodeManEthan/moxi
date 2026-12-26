// <moxi-ui-page>: the shell's own panel. With `route` "" it is Home, drawn by
// <moxi-ui-home>, and so is an address that opens Home's box (`box/<state>/<id>` for a
// past session, a name, a project, a seat or project preset, an earlier launch to run
// again or a preset's or helper's side sheet, and the empty sheets under `box/new`; see
// `isHomeRoute`): the shell names that path Home, and the box, which is the launcher's,
// reads the address itself. With `route` "modules" or under it,
// it is the Modules page, drawn by <moxi-ui-modules>, which reads the rest of the address.
// With `route` "settings" or under it, it is the Settings page, drawn by
// <moxi-ui-settings>, where ui's Phone group pairs a phone; the phone gets one line
// instead, since the gateway doesn't serve the Settings page's routes. The views carry no
// title of their own: the shell's top line names the page.
//
// The shell places a new element for each navigation, so `route` is read once.

import { css, html, LitElement } from "lit";
import { gateway, navigate } from "/m/ui/client.js";

import "./home.ts";
import "./modules.ts";
import "./settings.ts";
import { isHomeRoute, isModulesRoute } from "./shell.ts";

const TAG = "moxi-ui-page";
const STYLES = css`
  :host { display: block; min-width: 0; }
  h1 { margin: 0 0 calc(var(--moxi-gap) * 2); font-size: 1.4em; }
  p { margin: 0; overflow-wrap: anywhere; }
  a { color: var(--moxi-accent); }
  .bar { display: flex; flex-wrap: wrap; align-items: baseline; gap: var(--moxi-gap) calc(var(--moxi-gap) * 2);
         margin-bottom: calc(var(--moxi-gap) * 2); }
  .dim { color: var(--moxi-text-dim); }
  :focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: 2px; }
`;

export class UiPage extends LitElement {
  static styles = STYLES;

  static properties = {
    route: { type: String },
  };

  route = "";
  #view: "home" | "modules" | "settings" | "none" = "none";
  #route = "";

  connectedCallback(): void {
    super.connectedCallback();
    const raw = this.getAttribute("route") ?? this.route ?? "";
    const route = raw.replace(/^\/+|\/+$/g, "");
    this.#route = route;
    if (isHomeRoute(raw)) {
      this.#view = "home";
    } else if (isModulesRoute(route)) {
      this.#view = "modules";
    } else if (route === "settings" || route.startsWith("settings/")) {
      this.#view = "settings";
    } else {
      this.#view = "none";
    }
  }

  render() {
    if (this.#view === "home") return html`<moxi-ui-home></moxi-ui-home>`;
    if (this.#view === "modules") return html`<moxi-ui-modules route=${this.#route}></moxi-ui-modules>`;
    if (this.#view === "settings") return this.#settingsView();
    return html`<h1>Nothing is here</h1>
      <p>${this.#link("ui", "modules", "Open the Modules page")}.</p>`;
  }

  #link(module: string, route: string, text: string) {
    return html`<a href=${`/m/${module}/${route}`} @click=${(event: MouseEvent) => {
      if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      navigate(module, route);
    }}>${text}</a>`;
  }

  // --- the settings page ----------------------------------------------------------------

  #settingsView() {
    if (gateway()) {
      return html`<p class="dim" data-line="desk">Settings are changed at the desk, on the computer's Moxi page.</p>
        <div class="bar">${this.#link("ui", "", "Home")}</div>`;
    }
    return html`<moxi-ui-settings route=${this.#route}></moxi-ui-settings>`;
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, UiPage);
