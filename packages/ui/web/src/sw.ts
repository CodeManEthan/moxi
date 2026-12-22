// The gateway's worker, /sw.js, scope `/`. It shows the offline page when a navigation
// can't reach the gateway, and sends every other same-origin GET on.
//
// Nothing it answers comes from storage a page under this origin can write, a page another
// server left there included: it answers from the network or from its own bytes. Every GET
// it sends on goes with `cache: "reload"`, navigations included, so the browser's HTTP
// cache doesn't answer for it either. The offline page and its script are built into this
// file. The values it keeps are ones it noted itself, and each is read back only in a
// closed form: when the gateway last answered, as a number, and the zone and clock the
// gateway's document last carried, which it takes from a clone of each document it
// passes on and writes on the offline page's root.

import type { Reach } from "./gateway-model.ts";
import {
  ANSWERED, answerReach, answeredAt, CACHE, CLOCK, handling, KEPT, NAVIGATION_HEADER, navigationReach,
  OFFLINE_SCRIPT, offlineDocument, ownHeaders, rootTimes, ZONE,
} from "./worker-model.ts";
import type { RootTimes } from "./worker-model.ts";
import { checkedClock, checkedZone } from "./times.ts";

// The offline page and its built script, put into this file by the UI module's build.
declare const OFFLINE_HTML: string;
declare const OFFLINE_JS: string;

// The worker's own globals, which the page's DOM types don't hold.
interface ExtendableEvent extends Event {
  waitUntil(promise: Promise<unknown>): void;
}

interface FetchEvent extends ExtendableEvent {
  readonly request: Request;
  respondWith(answer: Response | Promise<Response>): void;
}

interface WindowClient {
  readonly url: string;
  navigate(url: string): Promise<unknown>;
}

interface WorkerScope {
  readonly location: Location;
  skipWaiting(): Promise<void>;
  readonly clients: {
    claim(): Promise<void>;
    matchAll(options: { type: "window" }): Promise<readonly WindowClient[]>;
  };
  addEventListener(type: "install" | "activate", fn: (event: ExtendableEvent) => void): void;
  addEventListener(type: "fetch", fn: (event: FetchEvent) => void): void;
}

const scope = self as unknown as WorkerScope;

/** How often, at most, the time the gateway last answered is written to the cache. */
const NOTE_MS = 10_000;

let answered: number | null = null;
let noted = 0;

/** Notes that the gateway answered now. */
async function heard(): Promise<void> {
  const now = Date.now();
  answered = now;
  if (now - noted < NOTE_MS) return;
  noted = now;
  const cache = await caches.open(CACHE);
  await cache.put(ANSWERED, new Response(String(now)));
}

/** When the gateway last answered: this worker's note, else the one it kept, read only as
 * a time in range; null when neither says. */
async function lastAnswered(): Promise<number | null> {
  if (answered !== null) return answered;
  try {
    const kept = await (await caches.open(CACHE)).match(ANSWERED);
    return kept === undefined ? null : answeredAt(await kept.text(), Date.now());
  } catch {
    return null;
  }
}

let shown: RootTimes | null = null;

/** The zone and clock the gateway's document last carried: this worker's note, else the
 * ones it kept, each read only in its closed form. */
async function lastTimes(): Promise<RootTimes> {
  if (shown !== null) return shown;
  try {
    const cache = await caches.open(CACHE);
    const zone = await cache.match(ZONE);
    const clock = await cache.match(CLOCK);
    shown = {
      zone: zone === undefined ? null : checkedZone(await zone.text()),
      clock: clock === undefined ? null : checkedClock(await clock.text()),
    };
    return shown;
  } catch {
    return { zone: null, clock: null };
  }
}

/** Notes the zone and clock on the root of `answer`, a document the gateway sent, when
 * they pass their closed forms and differ from what the worker holds. */
async function noteTimes(answer: Response): Promise<void> {
  const found = rootTimes(await answer.text());
  const held = await lastTimes();
  const cache = await caches.open(CACHE);
  if (found.zone !== null && found.zone !== held.zone) {
    await cache.put(ZONE, new Response(found.zone));
    shown = { ...(shown ?? held), zone: found.zone };
  }
  if (found.clock !== null && found.clock !== held.clock) {
    await cache.put(CLOCK, new Response(found.clock));
    shown = { ...(shown ?? held), clock: found.clock };
  }
}

/** Whether `answer` is a document of the gateway's own: a 200 of `text/html`. */
function isDocument(answer: Response): boolean {
  const type = (answer.headers.get("Content-Type") ?? "").split(";")[0].trim().toLowerCase();
  return answer.status === 200 && type === "text/html";
}

/** The offline page for `reach`, from this file's own copy. */
async function offline(reach: Reach): Promise<Response> {
  const html = offlineDocument(OFFLINE_HTML, reach, await lastAnswered(), await lastTimes());
  return new Response(html, { status: 200, headers: ownHeaders("text/html; charset=utf-8") });
}

/** One of the worker's own files: the offline page, read as the computer out of reach,
 * or its script. */
async function own(path: string): Promise<Response> {
  if (path === OFFLINE_SCRIPT) {
    return new Response(OFFLINE_JS, { status: 200, headers: ownHeaders("text/javascript; charset=utf-8") });
  }
  return await offline("away");
}

/** A navigation: sent on past the HTTP cache, marked as a navigation, its redirect left to
 * the browser. The offline page when there's no answer, or the tunnel's or the off one. */
async function navigation(event: FetchEvent): Promise<Response> {
  const headers = new Headers(event.request.headers);
  headers.set(NAVIGATION_HEADER, "1");
  let answer: Response;
  try {
    answer = await fetch(new Request(event.request, { cache: "reload", redirect: "manual", headers }));
  } catch {
    return await offline("away");
  }
  const reach = navigationReach(answer.status, answer.type);
  if (reach !== "up") return await offline(reach);
  event.waitUntil(heard());
  if (isDocument(answer)) event.waitUntil(noteTimes(answer.clone()).catch(() => undefined));
  return answer;
}

/** Any other same-origin GET: sent on past the HTTP cache. The network's answer, or its
 * failure. */
async function get(event: FetchEvent): Promise<Response> {
  const request = event.request;
  const answer = await fetch(new Request(request, { cache: request.cache === "no-store" ? "no-store" : "reload" }));
  if (answerReach(answer.status, answer.headers.get("Content-Type")) === "up") event.waitUntil(heard());
  return answer;
}

scope.addEventListener("install", (event) => {
  event.waitUntil(scope.skipWaiting());
});

/** Deletes every cache but the worker's, and in it every entry but the values it keeps. */
async function tidy(): Promise<void> {
  for (const name of await caches.keys()) {
    if (name !== CACHE) await caches.delete(name);
  }
  const cache = await caches.open(CACHE);
  for (const request of await cache.keys()) {
    if (!KEPT.includes(new URL(request.url).pathname)) await cache.delete(request);
  }
}

/** Loads each tab this worker now controls again, through it. WebKit answers a tab's first
 * navigation after its controller changes from the HTTP cache without asking the worker, so
 * a page another server cached there for a year, at a URL the tab opened before, would run
 * in this origin once. Loading the tab here makes that first navigation the worker's own;
 * the tab's later ones come through the fetch handler. A tab open when the worker first
 * takes it, or takes it after an update, reloads once. */
async function reloadTabs(): Promise<void> {
  for (const tab of await scope.clients.matchAll({ type: "window" })) {
    tab.navigate(tab.url).catch(() => undefined);
  }
}

scope.addEventListener("activate", (event) => {
  event.waitUntil(tidy().catch(() => undefined).then(() => scope.clients.claim()).then(() => reloadTabs()));
});

scope.addEventListener("fetch", (event) => {
  const request = event.request;
  const url = new URL(request.url);
  const how = handling(request.method, url, scope.location.origin, request.mode);
  if (how === "pass") return;
  if (how === "own") event.respondWith(own(url.pathname));
  else event.respondWith(how === "navigation" ? navigation(event) : get(event));
});
