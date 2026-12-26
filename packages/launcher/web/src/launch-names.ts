// <moxi-launcher-launch-names>: the launcher's facts for Home. It draws nothing; it reports,
// in a bubbling, composed `moxi-home-facts` event, what `launchNames` makes of
// `/api/running`: by session claim, `<harness>/<session id>`, the name of each running
// launch. Home hands those facts to the components that draw sessions, a name typed in the
// harness, which sessions gives, before these.
//
// It reads `/api/running` when it is connected, then follows the launcher's topic `running`
// and reads again every 30 seconds; it reads nothing of another module's. While the
// document is hidden its feed, timer and topic stop; it reads once when the document shows again.
// A read that fails, is refused or finds the launcher gone reports null; the next good read
// puts the facts back. It reports only when what it would say changed, and always once after
// its first read since it was connected.
//
// On the phone, which has no stream, it reads the same route on the timer alone: the route
// is the gateway's, and the phone's Sessions row reads the same names from it.

import { api, gateway, subscribe } from "/m/ui/client.js";

import { Feed, goodValue } from "./feed.ts";
import { HOME_FACTS_EVENT, launchNames, READ_MS } from "./launch-names-model.ts";
import { recordLaunchName } from "./reported-launch-names.ts";
import { parseRunning } from "./running-model.ts";
import type { Running } from "./running-model.ts";

const TAG = "moxi-launcher-launch-names";

export class LauncherLaunchNames extends HTMLElement {
  #feed: Feed<Running> | null = null;
  #timer: ReturnType<typeof setInterval> | null = null;
  #stop: (() => void) | null = null;
  /** The last report sent, as JSON; undefined until the first read since connecting. */
  #last: string | undefined = undefined;
  #shown = (): void => {
    if (document.visibilityState === "visible") this.#follow();
    else this.#pause();
  };

  connectedCallback(): void {
    if (this.shadowRoot === null) {
      // A constructed sheet, which the shell's content policy lets in where a <style>
      // element is refused: the element takes no room.
      const sheet = new CSSStyleSheet();
      sheet.replaceSync(":host { display: none; }");
      this.attachShadow({ mode: "open" }).adoptedStyleSheets = [sheet];
    }
    this.#last = undefined;
    document.addEventListener("visibilitychange", this.#shown);
    if (document.visibilityState === "visible") this.#follow();
  }

  disconnectedCallback(): void {
    document.removeEventListener("visibilitychange", this.#shown);
    this.#pause();
  }

  /** Reads once, then follows the timer and, at the desk, the topic. */
  #follow(): void {
    if (this.#feed !== null) return;
    const feed = new Feed<Running>(() => api("launcher", "api/running"), parseRunning, () => this.#report());
    this.#feed = feed;
    void feed.refresh().then(() => {
      if (gateway() || this.#feed !== feed || this.#stop !== null || document.visibilityState !== "visible") return;
      this.#stop = subscribe("launcher", "running", (data) => feed.topic(data));
    });
    this.#timer = setInterval(() => void feed.refresh(), READ_MS);
  }

  #pause(): void {
    this.#feed?.close();
    this.#feed = null;
    if (this.#timer !== null) clearInterval(this.#timer);
    this.#timer = null;
    this.#stop?.();
    this.#stop = null;
  }

  #report(): void {
    const feed = this.#feed;
    if (feed === null || feed.loading) return;
    const detail = launchNames(goodValue(feed));
    const text = JSON.stringify(detail);
    if (text === this.#last) return;
    this.#last = text;
    for (const { key, name } of detail?.facts ?? []) recordLaunchName(key, name);
    this.dispatchEvent(new CustomEvent(HOME_FACTS_EVENT, { detail, bubbles: true, composed: true }));
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, LauncherLaunchNames);
