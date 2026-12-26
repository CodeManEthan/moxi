// The launcher's facts for Home. The two components draw nothing. They report, in a
// bubbling, composed `moxi-home-facts` event, a name for each running launch by its
// session claim, `<harness>/<session id>`. Home ranks the `session-titles` report
// first, names typed in the harness second, and the `launch-names` report third.
//
// They share a read of `/api/running` when connected, then follow the topic `running`
// and reads again every 30 seconds; it reads nothing of another module's. While the
// document is hidden its feed, timer and topic stop; it reads once when the document shows again.
// A read that fails, is refused or finds the launcher gone reports null; the next good read
// puts the facts back. Each component reports on its first answer and when its report changes.
//
// On the phone, which has no stream, it reads the same route on the timer alone: the route
// is the gateway's, and the phone's Sessions row reads the same names from it.

import { api, gateway, subscribe } from "/m/ui/client.js";

import { Feed, goodValue } from "./feed.ts";
import { HOME_FACTS_EVENT, launchNames, READ_MS, sessionTitles } from "./launch-names-model.ts";
import { recordLaunchName } from "./reported-launch-names.ts";
import { parseRunning } from "./running-model.ts";
import type { Running } from "./running-model.ts";

const reports = new Set<(running: Running | null) => void>();
let feed: Feed<Running> | null = null;
let timer: ReturnType<typeof setInterval> | null = null;
let stop: (() => void) | null = null;

/** Reads once, then follows the timer and, at the desk, the topic. */
function follow(): void {
  if (feed !== null) return;
  const current = new Feed<Running>(() => api("launcher", "api/running"), parseRunning, () => {
    const running = goodValue(current);
    for (const report of reports) report(running);
  });
  feed = current;
  void current.refresh().then(() => {
    if (gateway() || feed !== current || document.visibilityState !== "visible") return;
    stop = subscribe("launcher", "running", (data) => current.topic(data));
  });
  timer = setInterval(() => void current.refresh(), READ_MS);
}

function pause(): void {
  feed?.close();
  feed = null;
  if (timer !== null) clearInterval(timer);
  timer = null;
  stop?.();
  stop = null;
}

function visibilityChanged(): void {
  if (document.visibilityState === "visible") follow();
  else pause();
}

abstract class LauncherNameFacts extends HTMLElement {
  protected abstract names: typeof launchNames;
  /** The last report sent, as JSON; undefined until the first read since connecting. */
  #last: string | undefined = undefined;

  connectedCallback(): void {
    if (this.shadowRoot === null) {
      // A constructed sheet, which the shell's content policy lets in where a <style>
      // element is refused: the element takes no room.
      const sheet = new CSSStyleSheet();
      sheet.replaceSync(":host { display: none; }");
      this.attachShadow({ mode: "open" }).adoptedStyleSheets = [sheet];
    }
    this.#last = undefined;
    reports.add(this.#report);
    document.addEventListener("visibilitychange", visibilityChanged);
    if (document.visibilityState === "visible") {
      follow();
      if (feed !== null && !feed.loading) this.#report(goodValue(feed));
    }
  }

  disconnectedCallback(): void {
    reports.delete(this.#report);
    if (reports.size !== 0) return;
    document.removeEventListener("visibilitychange", visibilityChanged);
    pause();
  }

  #report = (running: Running | null): void => {
    const detail = this.names(running);
    const text = JSON.stringify(detail);
    if (text === this.#last) return;
    this.#last = text;
    for (const { key, name } of detail?.facts ?? []) recordLaunchName(key, name);
    this.dispatchEvent(new CustomEvent(HOME_FACTS_EVENT, { detail, bubbles: true, composed: true }));
  };
}

export class LauncherLaunchNames extends LauncherNameFacts {
  protected names = launchNames;
}

class LauncherSessionTitles extends LauncherNameFacts {
  protected names = sessionTitles;
}

const NAMES_TAG = "moxi-launcher-launch-names";
const TITLES_TAG = "moxi-launcher-session-titles";
if (!customElements.get(NAMES_TAG)) customElements.define(NAMES_TAG, LauncherLaunchNames);
if (!customElements.get(TITLES_TAG)) customElements.define(TITLES_TAG, LauncherSessionTitles);
