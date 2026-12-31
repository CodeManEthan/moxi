// The shell document's own script, run by client.js in the one document: the top line,
// the band of pages and the panel for the URL. The band lies under the top line and moves
// the page down. Wider than a phone it is shown until the person hides it with the top
// line's page name, and the browser keeps that choice; at a phone's width it starts hidden
// on every page, the name opens it, and a pick, Escape, or a click or focus outside it
// hides it again. For `/m/<module>/<route>` it places `<moxi-<module>-page
// route="<route>">`. Moving between panels is `history.pushState`; the push stream and the
// top line stay. Everything is built with DOM calls and text nodes, never HTML strings. On
// the phone it hides Settings, which only the desk reaches, and a session that ends takes
// the page to the gateway's sign-in page (`location.replace`, past any page's hold), where
// the desk shows its signed-out notice. There the band holds only the pages the phone
// reads, each module's row saying so (`has_phone_page`), and ends with its foot: `This
// phone is <name>`, the name read once from `/gw/phone`, and `Sign out`, which posts
// `/api/signout` and on an answer that doesn't sign out says so under it. An installed
// module's page that isn't one is not placed: the panel holds the desk line, which says it
// opens at the desk, and a link to Home. First under the top line on every signed-in page
// it says `This phone reads only here.`, unless the shell mounts the phone's acts and the
// page's row says `has_phone_acts`; then the page's own sentence (`phoneLine`), taken only
// from the page placed now and cleared when the panel changes, which stands alone where
// the line is absent. Every move off the panel runs through the gate (`hold-model.ts`), so
// a page that holds is asked first.
// At the desk, while some module's install choice waits for review, one line before the page
// says how many and links to the Settings page's first module holding one
// (`review-model.ts`); it follows the band when the band is shown. It is read at the start,
// when the modules change, when the browser signs in again, and on the Settings page's
// `REVIEW_EVENT`. Every draw of the panel (at the start, at sign-in, because the modules
// changed it, or on a move within the document: a link, `navigate`, Back or Forward) waits
// while a read is out and is made in
// the task that puts the line in its place, so the line's arrival or absence never moves
// it: nothing of the page is there, to be seen, pressed or measured, before the line is.
//
// For `/w/<module>/<route>` it places the same page in the window form, which a pop-out
// opens: the top line is Moxi, then one line naming the page and the item it reads (the
// item as the page's frame names it, through `setWindowItem`), and `Back into the page` at
// the right in place of Settings, with no band of pages. `Back into the page` shows the
// route in the page of the window that opened this one, if that window is still there,
// and closes this one; else it opens the page here.
//
// On Home at the desk, a side is drawn only while a section fills it; on the phone no side
// is mounted at any width, and Home counts what needs you for itself. With none, nothing of either
// side is in the document and the page is as it is without them. A section is a module's
// block that declares `panel`: the shell places each once per visit to Home and removes
// it on leaving Home or when the module goes. A left section draws its rows under its
// heading and reports `moxi-panel-section` `{count, needs}` for its strip item. A right section draws nothing:
// it sends `moxi-panel-feed` `{tiles, items}`, and the shell draws the tiles over one feed
// (`feed.ts`). Sections may also come on the window event `moxi-panel-sections`
// (`panel-model.ts` reads the detail), drawn as headings. Each side is open or closed to a
// strip, kept in `localStorage`, and the page area is the window less what the two sides
// take.
//
// The needs list is kept here, once (`NeedsList`): Home hands its senders on
// `SENDERS_EVENT` and gets the count back, and the right toggle, the Waiting tile, its
// strip item and the Needs you filter draw from the same list at the same change.
//
// While a module announces a kind of pin (`pin_kind`), the left side is there with the
// Pinned section first (`pinned.ts`): the pins in order, a finder to pin more, and an item
// on the left strip for `Pinned` and for each pin. With no kind, nothing of it is drawn
// and nothing is asked for.
//
// The panel keys (`panelKey`): `[` opens or closes the left side, `]` the right, `\` closes
// both or brings back what was open, and `P` presses the focused row's `<moxi-ui-pin>`, or
// unpins a focused row of Pinned. They act outside text fields and modal dialogs only,
// once for a key held down, and only while the root's `data-panel-keys` is not `off`
// (`panels.keys`); then the toggles' tooltips name them. While the launch box's options panel is open, `]` does nothing and `\` takes the
// left side alone.

import { readBoxRoute } from "./box-address.ts";
import { arrangeChildren } from "./child-order.ts";
import type { ComponentInfo } from "./client.ts";
import { FeedView, diamond } from "./feed.ts";
import { mergeFeed, readFeed } from "./feed-model.ts";
import type { Feed } from "./feed-model.ts";
import { NeedsList, readHanded, SENDERS_EVENT } from "./home-count-model.ts";
import { PinnedView } from "./pinned.ts";
import type { Clock, PinsValue } from "./pinned.ts";
import type { PinAnswer } from "./pin.ts";
import type { Count } from "./home-count-model.ts";
import { CLEAR_PX, columnMoves, optionsReserve, readSide } from "./home-model.ts";
import {
  DOCK_FROM, LEFT_DEFAULT, LEFT_MAX, LEFT_MIN, NUDGE_PX, PANELS_STORAGE, PHONE_PX, RIGHT_DEFAULT, RIGHT_MAX,
  RIGHT_MIN, bothKey, canOpen, clampWidth, intent, isFilter, keysOn, layout, nudge, panelKey, readKept,
  readSections, stripCount, stripIndex, toggleTip, windowKind, writeKept,
} from "./panel-model.ts";
import type { FeedFilter, PageFrame, Section, Side } from "./panel-model.ts";
import { bindOpen, setShowsState } from "./panels.ts";
import type { Gate } from "./hold-model.ts";
import { freshN } from "./passkey.ts";
import type { UpstreamState } from "./push.ts";
import { placeOnceMore, scriptFailure } from "./place-model.ts";
import type { Named } from "./place-model.ts";
import { PageSentence, readsParts } from "./reads-model.ts";
import { REVIEW_EVENT, reviewLine } from "./review-model.ts";
import type { Review } from "./review-model.ts";
import { isTextField } from "./text-field.ts";
import type { PanelBlock, PinKind } from "./views.ts";
import { BACK_INTO, backInto, pagePathOf, where as whereIn, windowLine } from "./window-model.ts";

/** One installed module as the band sees it. */
export interface PanelModule {
  name: string;
  /** Its component named `page`, when the shell can place it. */
  page: ComponentInfo | null;
  /** Why its `page` was refused, when it was. */
  refused: string | null;
  /** Whether its row says `has_phone_page`: its page is one the phone reads. */
  hasPhonePage: boolean;
  /** Whether its row says `has_phone_acts`: the phone runs an act of its page's. */
  hasPhoneActs: boolean;
}

/** What the shell takes from client.js. */
export interface ShellDeps {
  /** The page came through the gateway, on the phone. */
  gateway: boolean;
  /** The shell mounts the phone's acts (`gatewayActs`). */
  acts: boolean;
  installed(module: string): boolean;
  known(module: string): boolean;
  /** The installed modules' side panel blocks, in their order. */
  blocks(): PanelBlock[];
  /** The kinds of pin the installed modules announce (`pinKinds`). */
  pinKinds(): PinKind[];
  /** The pins with the file's state, on the tab's one subscription to `ui.pins`. */
  pinsValue(fn: (value: PinsValue) => void): () => void;
  pin(kind: string, key: string, label: string): Promise<PinAnswer>;
  unpin(kind: string, key: string): Promise<PinAnswer>;
  /** The pin act's `move`: before the pin named, or to the end for null. */
  move(kind: string, key: string, before: { kind: string; key: string } | null): Promise<PinAnswer>;
  toast(text: string, action?: { label: string; run: () => void }): unknown;
  /** A clock for a line shown only after a while (`WaitClock`). */
  clock(dueMs: number): Clock;
  /** Places a component; `made` gets the element before it is connected. */
  place(host: Element, module: string, name: string, attrs?: Record<string, string>,
        made?: (element: Element) => void): Promise<Element | null>;
  modules(): PanelModule[];
  onModules(fn: () => void): void;
  onSession(fn: (signedIn: boolean) => void): void;
  onState(fn: (state: UpstreamState) => void): void;
  state(module: string): UpstreamState | null;
  setNavigator(fn: (module: string, route: string) => void): void;
  /** Hands the shell `phoneLine`'s calls: the element that called and its sentence. */
  setPhoneLine(fn: (page: Element, text: unknown) => void): void;
  /** The gate every move off the panel runs through, and a page's hold on it. */
  gate: Gate;
  /** On the phone, `POST /api/signout`: the answer's status, 0 for none. */
  signOut(): Promise<number>;
  /** On the phone, the device's name from `GET /gw/phone`; null when it gave none. */
  phoneName(): Promise<string | null>;
  /** The install choices due for review (`GET /m/ui/api/settings/review`); null when the read
   * gave nothing the shell can use. */
  review(): Promise<Review | null>;
}

/** The module and route the URL path names, and whether it is the window form
 * (`/w/<module>/<route>`); null for a path outside `/m/<module>/` and `/w/<module>/`. */
export function where(pathname: string): { module: string; route: string; windowed: boolean } | null {
  return whereIn(pathname);
}

/** The `localStorage` item that holds the person's choice for the band wider than a
 * phone: `hidden` once they hide it with the page-name button, `shown` once they show it
 * again. With nothing stored the band is shown. */
export const BAND_STORAGE = "moxi-ui-band";

/** The widths at which the band starts hidden on every page, opened by the page-name
 * button, and keeps no choice; shell.css lays it out one name per line there. */
export const NARROW_BAND = `(max-width: ${PHONE_PX}px)`;

/** Whether the band is shown for a choice `stored` in `BAND_STORAGE`, at a phone's width
 * or wider (`narrow`), in the window form or not: wider than a phone and outside the
 * window form, shown unless the person hid it. */
export function bandStartsShown(stored: string | null, narrow: boolean, windowed: boolean): boolean {
  return !narrow && !windowed && stored !== "hidden";
}

let bandShown = false;

/** Whether the shell's band of pages is open at a phone's width, where the page then takes
 * no list key: Escape closes the band alone. Wider, the shown band leaves the keys to the
 * page. */
export function isBandOpen(): boolean {
  return bandShown;
}

let windowItem: string | null = null;
let windowDrawn: (() => void) | null = null;

/** Names the item the window form reads, on its line and in the document's title; null
 * names none. Outside the window form it changes nothing shown. */
export function setWindowItem(item: string | null): void {
  windowItem = item;
  windowDrawn?.();
}

/** Whether `route` is Home or names a state of Home's box. */
export function isHomeRoute(route: string): boolean {
  return /^\/*$/.test(route) || readBoxRoute(route) !== null;
}

/** Whether `route`, ui's own after `/m/ui/`, is the Modules page's: `modules` or a route
 * under it. */
export function isModulesRoute(route: string): boolean {
  const bare = route.replace(/\/+$/, "");
  return bare === "modules" || bare.startsWith("modules/");
}

/** A page's group in the band: the pages of a day's work, then the pages that set Moxi up. */
export type Group = "daily" | "setup";

export const GROUPS: readonly Group[] = ["daily", "setup"];

/** One name in the band. */
export interface BandEntry {
  module: string;
  route: string;
  title: string;
  group: Group;
}

/**
 * The band's entries, in the order shown: the shell's own Home first in `daily`, each
 * module's placed page by its `order` and then its title within its group, and the
 * shell's own Modules last in `setup`. A group that is not `daily` reads as `setup` and
 * an order that is no number as 500. A page whose `band_unless` names a module of
 * `modules` is left out; its address still opens it. Settings is not in the band; the top
 * line holds it. On the `phone` the band keeps only the pages whose module says
 * `hasPhonePage`, Home and Modules by ui's own, and an emptied group is left out.
 */
export function bandEntries(modules: PanelModule[], phone = false): BandEntry[] {
  const present = new Set(modules.map((item) => item.name));
  const shown = (page: ComponentInfo): boolean => !(page.band_unless ?? []).some((name) => present.has(name));
  const read = (item: PanelModule): boolean => !phone || item.hasPhonePage;
  const pages = modules.filter((item) => item.name !== "ui" && item.page !== null && shown(item.page) && read(item)).map((item) => {
    const page = item.page as ComponentInfo;
    const group: Group = page.group === "daily" ? "daily" : "setup";
    return { module: item.name, route: "", title: page.title, group,
             order: typeof page.order === "number" ? page.order : 500 };
  }).sort((a, b) => a.order - b.order || (a.title < b.title ? -1 : a.title > b.title ? 1 : 0)
                    || (a.module < b.module ? -1 : 1));
  const of = (group: Group): BandEntry[] => pages.filter((item) => item.group === group)
    .map(({ module, route, title }) => ({ module, route, title, group }));
  const ui = phone ? modules.find((item) => item.name === "ui")?.hasPhonePage === true : true;
  const home: BandEntry[] = ui ? [{ module: "ui", route: "", title: "Home", group: "daily" }] : [];
  const own: BandEntry[] = ui ? [{ module: "ui", route: "modules", title: "Modules", group: "setup" }] : [];
  return [...home, ...of("daily"), ...of("setup"), ...own];
}

/** The band's foot's first line on the phone, for the device name `/gw/phone` gave; null
 * when it gave none, and the foot is `Sign out` alone. */
export function phoneFoot(name: string | null): string | null {
  return name === null ? null : `This phone is ${name}`;
}

/** The device name in a `/gw/phone` answer: the `name` of a 200, trimmed; null for any
 * other answer, an unmarked 403 for a device that is gone among them, or an empty name. */
export function phoneNameOf(status: number, data: unknown): string | null {
  if (status !== 200 || typeof data !== "object" || data === null) return null;
  const { name } = data as { name?: unknown };
  return typeof name === "string" && name.trim() !== "" ? name.trim() : null;
}

/** The dim line under `Sign out` for the status `/api/signout` answered (0 for no answer)
 * from the computer at `host`; null when the phone is signed out (200) or was already
 * (403), and the shell goes to the sign-in page. */
export function signOutLine(status: number, host: string): string | null {
  if (status === 200 || status === 403) return null;
  if (status === 0) return "Not signed out: no answer from the computer.";
  if (status === 503) return `Not signed out: Moxi on ${host} has no address for phones right now.`;
  return `Not signed out: the computer answered ${status}.`;
}

/** The gateway's sign-in page, with a new `n` each time so no cached answer serves it. */
export function signInPath(n: string): string {
  return `/signin?n=${n}`;
}

/** The desk line's words, for a page at `title` the phone doesn't read. */
export function deskLine(title: string): string {
  return `${title} opens at the desk, on the computer's Moxi page.`;
}

/** Whether the shell on the `phone` leaves `item`'s page unplaced and draws the desk line:
 * a module's own page, placed, that its row doesn't say is the phone's. */
export function atDeskOnly(phone: boolean, item: PanelModule): boolean {
  return phone && item.name !== "ui" && item.page !== null && !item.hasPhonePage;
}

/** Whether the phone's reads-only line shows over the page of `placed`, the module whose
 * page the shell has placed (null for a desk line, a message or nothing placed): it is
 * absent only where the shell has mounted the phone's `acts` and that module's row says
 * `has_phone_acts`. */
export function readsLineShown(acts: boolean, placed: string | null, modules: PanelModule[]): boolean {
  if (!acts || placed === null) return true;
  return modules.find((mod) => mod.name === placed)?.hasPhoneActs !== true;
}

/** Whether the band's `entry` is the page at `at`. Modules is current on `modules` and
 * every route under it. No entry is current on a settings route, or on a route of the
 * shell's own that is neither Home nor Modules. */
export function isCurrent(entry: { module: string; route: string }, at: { module: string; route: string } | null): boolean {
  if (at === null || at.module !== entry.module) return false;
  if (entry.module !== "ui") return true;
  const route = at.route.replace(/\/+$/, "");
  if (entry.route === "") return isHomeRoute(at.route);
  if (entry.route === "modules" && isModulesRoute(route)) return true;
  return route === entry.route;
}

/**
 * The name the top line gives the page at `at`: Home, Modules or Settings on the shell's
 * own routes, another module's `page` title on its routes. Null when no page is there to
 * name, and the panel holds a message of the shell's own.
 */
export function pageName(at: { module: string; route: string } | null, modules: PanelModule[]): string | null {
  if (at === null) return null;
  if (at.module === "ui") {
    const route = at.route.replace(/\/+$/, "");
    if (isHomeRoute(at.route)) return "Home";
    if (isModulesRoute(route)) return "Modules";
    return route === "settings" || route.startsWith("settings/") ? "Settings" : null;
  }
  return modules.find((item) => item.name === at.module)?.page?.title ?? null;
}

/** The name the top line shows for the page at `at`: `pageName`'s, except on the phone,
 * where a settings route names Home, the one page its line sends the phone to. */
export function topName(gateway: boolean, at: { module: string; route: string } | null,
                        modules: PanelModule[]): string | null {
  const named = pageName(at, modules);
  return gateway && at !== null && at.module === "ui" && named === "Settings" ? "Home" : named;
}

/** Whether the top line shows its right-hand `Settings`: not on the phone, which only the
 * desk reaches, and not on the Settings page itself. */
export function settingsShown(gateway: boolean, at: { module: string; route: string } | null): boolean {
  return !gateway && !(at !== null && at.module === "ui" && pageName(at, []) === "Settings");
}

/**
 * What the panel at `at` is, for telling whether an event changed it: its module, the
 * page's name and the module's page facts. On the gateway this includes whether the
 * phone reads it. An address a page writes for itself keeps the panel placed.
 */
export function panelSignature(at: { module: string; route: string } | null, modules: PanelModule[],
                               installed: boolean, known: boolean, gateway = false): string {
  if (at === null) return "none";
  const item = modules.find((mod) => mod.name === at.module);
  const facts = [at.module, pageName(at, modules), installed, known, item?.page?.url ?? "",
                 item?.page?.contract ?? "", item?.page?.title ?? "", item?.refused ?? ""];
  if (gateway) facts.push(item?.hasPhonePage ?? false);
  return JSON.stringify(facts);
}

/** Where the focus is when Tab is pressed with the band open: the page-name button,
 * `Settings`, the band's name at that index, or elsewhere (null). */
export type TabFrom = "button" | "settings" | number | null;

/** What the shell does with that Tab: focus the band's first or last name, the button or
 * `Settings`; close the band and leave the Tab to the browser; or nothing (null). */
export type TabMove = "first" | "last" | "button" | "settings" | "close" | null;

/**
 * Keeps Tab with the band opened at a phone's width in the order it is seen, the band's
 * `names` stops between the page-name button and `Settings` (`back` for Shift+Tab): its
 * names, and on the phone its foot's `Sign out` last. From
 * the band's last stop Tab goes to `Settings`, or with `Settings` hidden closes the band;
 * from `Settings` it closes the band. Either close lets the browser's Tab go on into the
 * page past the hidden names.
 */
export function bandTab(from: TabFrom, names: number, back: boolean, settingsShown: boolean): TabMove {
  if (names === 0) return null;
  if (back) {
    if (from === "settings") return "last";
    return from === 0 ? "button" : null;
  }
  if (from === "button") return "first";
  if (from === "settings") return "close";
  if (from === names - 1) return settingsShown ? "settings" : "close";
  return null;
}

/** What a panel load came to: the element placed, or the error panel to show; null when
 * another load began meanwhile. */
export type PanelLoad = { placed: Element } | { error: Named } | null;

/**
 * Places `module`'s panel with `place`, with `check` asking a fetch of its script why it
 * gave no element, and one more try when the script answers fine (`placeOnceMore`). A
 * failure `check` names is the error panel; after the second try it is that the panel did
 * not load.
 */
export async function loadPanel(module: string, place: () => Promise<Element | null>,
                                check: () => Promise<Named | null>,
                                current: () => boolean): Promise<PanelLoad> {
  const load = await placeOnceMore(place, check, current);
  if (load === null || "placed" in load) return load;
  return { error: load.failure ?? { title: `${module}'s panel did not load`,
    lines: [`${module}'s panel script could not be loaded. Run moxi doctor ${module} to see why.`] } };
}

function el<K extends keyof HTMLElementTagNameMap>(tag: K, text?: string): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  return node;
}

const SVG_NS = "http://www.w3.org/2000/svg";
const FRAME_EVENT = "moxi-page-frame";
const SECTIONS_EVENT = "moxi-panel-sections";
const SECTION_EVENT = "moxi-panel-section";
const FEED_EVENT = "moxi-panel-feed";

/** A placed panel block, with what it last reported. */
interface Seated {
  block: PanelBlock;
  key: string;
  host: HTMLElement;
  count: number;
  needs: boolean;
  feed: Feed | null;
}

/** One item of a strip. */
interface StripItem {
  id: string;
  label: string;
  /** A glyph's name, `diamond` for the Waiting item's, or "" for no named glyph. */
  icon: string;
  count: number;
  /** Whether the count is amber. */
  waits: boolean;
  /** The filter a click opens the right side at; null for the side as it stands. */
  filter: FeedFilter | null;
  /** The accessible name and the words beside the strip, in place of the label and count. */
  name?: string;
  /** A `<moxi-ui-mark>` state drawn plain at the glyph's foot. */
  mark?: string;
  /** Words drawn in place of a glyph. */
  text?: string;
  /** Whether it is one pin's item. */
  pin?: boolean;
  /** What a press does once the side is open. */
  opens?: () => void;
}

/** The rows `P` looks in for a pin: list items, table rows and the kit's rows. */
const PIN_ROWS = "li, tr, [role=row], [role=listitem], moxi-ui-row";

/** A `<moxi-ui-pin>`, as `P` presses it. */
type PinControl = Element & { toggle?: () => Promise<void> };

/** Whether a key event's composed `path` passes through an open modal dialog, which keeps
 * the page behind it still. */
function inModal(path: readonly EventTarget[]): boolean {
  return path.some((node) => node instanceof HTMLDialogElement && node.matches(":modal"));
}

/** Whether focus is retargeted to a closed shadow host that cannot itself take focus. */
function hasHiddenFocus(node: Element | null): boolean {
  if (!(node instanceof HTMLElement) || node.shadowRoot !== null || node.hasAttribute("tabindex")
      || node.tabIndex !== -1 || node === document.body || node === document.documentElement) return false;
  const root = node.getRootNode();
  if (!(root instanceof Document || root instanceof ShadowRoot) || root.activeElement !== node) return false;
  // Browsers can focus a scroll area even though its tabIndex is -1.
  const { overflowX, overflowY } = getComputedStyle(node);
  const scrollsX = (overflowX === "auto" || overflowX === "scroll") && node.scrollWidth > node.clientWidth;
  const scrollsY = (overflowY === "auto" || overflowY === "scroll") && node.scrollHeight > node.clientHeight;
  return !scrollsX && !scrollsY;
}

/** Whether `node` starts a row. The kit row's internal table lines are part of the host row. */
function isPinRow(node: Element): boolean {
  if (!node.matches(PIN_ROWS)) return false;
  const parent = node.parentNode;
  return !(node.localName === "div" && node.getAttribute("role") === "row"
    && parent instanceof ShadowRoot && parent.host.localName === "moxi-ui-row");
}

/** The first pin among `parent`'s displayed descendants, stopping at any other row. */
function pinIn(parent: Element | ShadowRoot): PinControl | null {
  const parts = parent instanceof HTMLSlotElement && parent.assignedNodes().length > 0
    ? parent.assignedElements() : parent.children;
  for (const part of parts) {
    if (isPinRow(part)) continue;
    if (part.localName === "moxi-ui-pin") return part;
    const found = pinIn(part.shadowRoot ?? part);
    if (found !== null) return found;
  }
  return null;
}

/** The focused pin control, or the pin in the nearest row on the key event's path. */
function rowPin(path: readonly EventTarget[]): PinControl | null {
  for (const node of path) {
    if (!(node instanceof Element)) continue;
    if (node.localName === "moxi-ui-pin") return node;
    if (isPinRow(node)) return pinIn(node.shadowRoot ?? node);
  }
  return null;
}

/** The shell's side panels: the toggles, the strips and the open sides. The page stays
 * in its frame whether the sides are drawn or not. */
function mountPanels(root: HTMLElement, top: HTMLElement, panel: HTMLElement, settings: HTMLElement,
                     deps: Pick<ShellDeps, "blocks" | "place" | "gateway" | "pinKinds" | "pinsValue" | "pin" | "unpin"
                                 | "move" | "toast" | "clock">): { draw: () => void; seat: () => void } {
  let kept = readKept(null);
  try {
    kept = readKept(localStorage.getItem(PANELS_STORAGE));
  } catch {
    // A blocked store reads as the defaults.
  }
  /** What this visit chose, for the kind of window it was chosen in (`windowKind`). */
  let session: { left: boolean | null; right: boolean | null } = { left: null, right: null };
  let kind = windowKind(window.innerWidth);
  let sections: Section[] = [];
  let seeded: Section[] = [];
  const seated = new Map<string, Seated>();
  /** Where every placed block's host waits while its side's panel isn't drawn. */
  const held = el("div");
  held.className = "moxi-panel-held";
  held.hidden = true;
  root.append(held);
  const list = new NeedsList();
  let count: Count | null = null;
  let needs = 0;
  let filter: FeedFilter = "needs";
  let optionsWidth = 0;
  /** How much of the page area Home wants clear of the options panel before it moves. */
  let optionsClear = CLEAR_PX;
  let current: PageFrame | null = null;
  const body = root.querySelector(".moxi-body") as HTMLElement;
  const area = root.querySelector(".moxi-page-area") as HTMLElement;
  const readScrollTop = (): number => root.hasAttribute("data-panels") ? panel.scrollTop : window.scrollY;
  let lastScrollTop = readScrollTop();
  let lastWidth = window.innerWidth;
  const rememberScroll = (): void => { lastScrollTop = readScrollTop(); };
  panel.addEventListener("scroll", rememberScroll, { passive: true });
  window.addEventListener("scroll", rememberScroll, { passive: true });
  let leftAside: HTMLElement | null = null;
  let rightAside: HTMLElement | null = null;
  let backdrop: HTMLElement | null = null;
  let label: HTMLElement | null = null;
  const leftButton = toggleButton("left");
  const rightButton = toggleButton("right");
  const feed = new FeedView({
    scroller: () => rightAside?.querySelector<HTMLElement>(".moxi-open") ?? null,
    onFilter: (next) => {
      filter = next;
      draw();
    },
  });
  const pinned = new PinnedView({
    gateway: deps.gateway, kinds: deps.pinKinds, pinsValue: deps.pinsValue, pin: deps.pin, unpin: deps.unpin,
    move: deps.move, place: deps.place, toast: deps.toast, clock: deps.clock, onStrip: () => draw(),
  });
  const hasKinds = (): boolean => deps.pinKinds().length > 0;
  /** The frame's height the strip last fitted its pins to. */
  let frameHeight = 0;
  const rightCount = el("span");
  rightCount.className = "moxi-panel-count";
  rightCount.hidden = true;
  rightButton.append(rightCount);
  /** The sides `\` closed last, which it brings back. */
  let brought: Side[] = [];

  /** The toggles' tooltips, which name their keys while the root has them on. */
  function titleToggles(): void {
    const on = keysOn(document.documentElement.dataset.panelKeys);
    leftButton.title = toggleTip("left", on);
    rightButton.title = toggleTip("right", on);
  }
  titleToggles();
  // The settings view sets the root's `data-panel-keys` after a save.
  new MutationObserver(titleToggles).observe(document.documentElement,
                                             { attributes: true, attributeFilter: ["data-panel-keys"] });

  function save(): void {
    try {
      localStorage.setItem(PANELS_STORAGE, writeKept(kept));
    } catch {
      // Kept for this load only.
    }
  }

  function onHome(): boolean {
    const at = where(location.pathname);
    return at !== null && at.module === "ui" && !at.windowed && isHomeRoute(at.route);
  }

  function toggleButton(side: Side): HTMLButtonElement {
    const button = el("button");
    button.type = "button";
    button.className = "moxi-panel-toggle";
    button.dataset.side = side;
    button.append(document.createTextNode(side === "left" ? "Pinned" : "Needs you"));
    button.addEventListener("click", () => onToggle(side, false));
    return button;
  }

  function onToggle(side: Side, forceOpen: boolean): void {
    if (side === "right" && optionsWidth > 0) return;
    const now = intent(window.innerWidth, kept, session)[side];
    setOpen(side, forceOpen ? true : !now);
    draw();
  }

  /** Opens or closes `side` for this visit, and keeps it in a docking window. */
  function setOpen(side: Side, next: boolean): void {
    session[side] = next;
    if (window.innerWidth >= DOCK_FROM) {
      kept[side].open = next;
      save();
    }
  }

  /** `[`, `]` or `\`: true when a side there took it. The right side takes none while the
   * options panel is over it. */
  function onSideKey(key: Side | "both"): boolean {
    const now = current;
    if (now === null) return false;
    const there = (["left", "right"] as const).filter((side) => now[side].pose !== "none"
                                                             && !(side === "right" && optionsWidth > 0));
    if (key !== "both") {
      if (!there.includes(key)) return false;
      onToggle(key, false);
      return true;
    }
    if (there.length === 0) return false;
    const open = there.filter((side) => now[side].pose === "docked" || now[side].pose === "over");
    const next = bothKey(there, open, brought);
    brought = next.kept;
    for (const side of there) setOpen(side, next.open.includes(side));
    draw();
    return true;
  }

  function glyph(name: string): HTMLElement {
    const node = document.createElement("moxi-ui-icon");
    node.setAttribute("name", name);
    return node;
  }

  function sectionBlock(section: Section): HTMLElement {
    const box = el("section");
    box.className = "moxi-panel-block";
    box.dataset.section = section.id;
    const head = el("h2");
    if (section.icon !== "") head.append(glyph(section.icon));
    head.append(el("span", section.title));
    box.append(head);
    const host = seated.get(section.id)?.host;
    if (host !== undefined) box.append(host);
    return box;
  }

  /** The sections: the placed blocks', then those the window event brought, by order. */
  function gather(): void {
    const own: Section[] = [...seated.values()].map((item) => ({
      side: item.block.side, id: item.key, title: item.block.title, icon: item.block.icon,
      order: item.block.order, count: item.count,
    }));
    const ids = new Set(own.map((item) => item.id));
    sections = [...own, ...seeded.filter((item) => !ids.has(item.id))]
      .sort((a, b) => a.order - b.order || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
    feed.setFeeds([...seated.values()].filter((item) => item.block.side === "right" && item.feed !== null)
      .map((item) => ({ order: item.block.order, feed: item.feed as Feed })));
  }

  /** Keeps the named panel blocks for this visit to Home. */
  function seat(): void {
    const home = onHome();
    const blocks = home ? deps.blocks() : [];
    const wanted = new Map(blocks.map((block) => [`${block.module}.${block.name}`, block]));
    for (const [key, item] of seated) {
      if (wanted.has(key)) continue;
      item.host.remove();
      seated.delete(key);
    }
    for (const [key, block] of wanted) {
      const old = seated.get(key);
      if (old !== undefined) {
        old.block = block;
        continue;
      }
      const host = el("div");
      host.className = "moxi-panel-host";
      const item: Seated = { block, key, host, count: 0, needs: false, feed: null };
      host.addEventListener(SECTION_EVENT, (event) => {
        event.stopPropagation();
        const detail = (event as CustomEvent).detail as { count?: unknown; needs?: unknown } | null;
        const next = typeof detail?.count === "number" && Number.isFinite(detail.count) && detail.count > 0
          ? Math.floor(detail.count) : 0;
        item.count = next;
        item.needs = typeof detail?.needs === "number" && detail.needs > 0;
        gather();
        draw();
      });
      host.addEventListener(FEED_EVENT, (event) => {
        event.stopPropagation();
        const next = readFeed(block.module, (event as CustomEvent).detail);
        if (next === null) return;
        item.feed = mergeFeed(item.feed, next);
        gather();
        draw();
      });
      held.append(host);
      seated.set(key, item);
      void deps.place(host, block.module, block.name);
    }
    gather();
    if (!home || !hasKinds()) {
      if (pinned.started) pinned.stop();
      pinned.element.remove();
    } else {
      pinned.refresh();
    }
  }

  /** A side's strip items: the left's sections; the right's Waiting on you, then each
   * section's tile, or the section itself where it sends none. */
  function stripItems(side: Side): StripItem[] {
    const mine = sections.filter((item) => item.side === side);
    const plain = (section: Section): StripItem => ({
      id: section.id, label: section.title, icon: section.icon, count: section.count,
      waits: seated.get(section.id)?.needs ?? false, filter: null,
    });
    if (side === "left") {
      frameHeight = body.clientHeight;
      return [...pinned.strip(frameHeight, mine.length), ...mine.map(plain)];
    }
    const waiting: StripItem = { id: "ui:needs", label: "Waiting on you", icon: "diamond", count: needs, waits: true,
                                 filter: "needs" };
    return [waiting, ...mine.map((section) => {
      const tile = seated.get(section.id)?.feed?.tile ?? null;
      const item: StripItem = tile === null ? plain(section) : {
        id: tile.key, label: tile.label, icon: section.icon, count: tile.count ?? 0,
        waits: false, filter: isFilter(tile.opens) ? tile.opens : null,
      };
      if (item.icon === "") item.text = Array.from(item.label.trim())[0] ?? "?";
      return item;
    })];
  }

  function onStripKey(strip: HTMLElement, event: KeyboardEvent): void {
    const buttons = [...strip.querySelectorAll("button")];
    const at = buttons.indexOf(document.activeElement as HTMLButtonElement);
    const next = stripIndex(at < 0 ? 0 : at, buttons.length, event.key);
    if (next === null) return;
    event.preventDefault();
    buttons.forEach((button, index) => { button.tabIndex = index === next ? 0 : -1; });
    buttons[next].focus();
  }

  function onSepKey(side: Side, sep: HTMLElement, event: KeyboardEvent): void {
    const grow = side === "left" ? "ArrowRight" : "ArrowLeft";
    const shrink = side === "left" ? "ArrowLeft" : "ArrowRight";
    if (event.key !== grow && event.key !== shrink) return;
    event.preventDefault();
    kept[side].width = nudge(side, kept[side].width, event.key === grow ? NUDGE_PX : -NUDGE_PX);
    save();
    draw();
    sep.focus();
  }

  function onDrag(side: Side, sep: HTMLElement, event: PointerEvent): void {
    if (event.button !== 0) return;
    event.preventDefault();
    const startX = event.clientX;
    const startW = kept[side].width;
    const move = (ev: PointerEvent): void => {
      const delta = ev.clientX - startX;
      kept[side].width = clampWidth(side, side === "left" ? startW + delta : startW - delta);
      draw();
    };
    const up = (): void => {
      sep.removeEventListener("pointermove", move);
      sep.removeEventListener("pointerup", up);
      save();
    };
    sep.setPointerCapture(event.pointerId);
    sep.addEventListener("pointermove", move);
    sep.addEventListener("pointerup", up);
  }

  function sideEl(side: Side): HTMLElement {
    const aside = el("aside");
    aside.className = "moxi-side";
    aside.dataset.side = side;
    aside.id = side === "left" ? "moxi-side-left" : "moxi-side-right";
    aside.tabIndex = -1;
    aside.setAttribute("aria-label", side === "left" ? "Pinned" : "Needs you");
    const strip = el("div");
    strip.className = "moxi-strip";
    strip.setAttribute("role", "toolbar");
    strip.setAttribute("aria-orientation", "vertical");
    strip.setAttribute("aria-label", side === "left" ? "Pinned" : "Needs you");
    strip.addEventListener("keydown", (event) => onStripKey(strip, event));
    const open = el("div");
    open.className = "moxi-open";
    if (side === "right") open.addEventListener("scroll", () => feed.scrolled(), { passive: true });
    const sep = el("div");
    sep.className = "moxi-sep";
    sep.setAttribute("role", "separator");
    sep.setAttribute("aria-orientation", "vertical");
    sep.tabIndex = 0;
    const min = side === "left" ? LEFT_MIN : RIGHT_MIN;
    const max = side === "left" ? LEFT_MAX : RIGHT_MAX;
    sep.setAttribute("aria-valuemin", String(min));
    sep.setAttribute("aria-valuemax", String(max));
    sep.setAttribute("aria-label", side === "left" ? "Resize the Pinned panel" : "Resize the Needs you panel");
    sep.addEventListener("keydown", (event) => onSepKey(side, sep, event));
    sep.addEventListener("pointerdown", (event) => onDrag(side, sep, event));
    sep.addEventListener("dblclick", () => {
      kept[side].width = side === "left" ? LEFT_DEFAULT : RIGHT_DEFAULT;
      save();
      draw();
    });
    aside.append(strip, open, sep);
    return aside;
  }

  let labelButton: HTMLElement | null = null;
  /** Shows a strip item's words beside the strip, or hides them with null. */
  function showLabel(side: Side, button: HTMLElement | null): void {
    if (label === null) return;
    labelButton = button;
    label.hidden = button === null;
    if (button === null) return;
    const box = button.getBoundingClientRect();
    const frameTop = body.getBoundingClientRect().top;
    let centre = box.top + box.height / 2;
    label.textContent = button.getAttribute("aria-label");
    const pin = button.hasAttribute("data-pin");
    label.toggleAttribute("data-pin", pin);
    label.dataset.side = side;
    if (pin) {
      const half = label.getBoundingClientRect().height / 2;
      centre = Math.max(Math.max(0, frameTop) + half, Math.min(centre, window.innerHeight - half));
    }
    label.style.top = `${centre - frameTop}px`;
  }

  /** A side that lies over the page starts where the frame does. The frame gives way to a
   * line the shell shows above it at any time, so its size is watched. */
  const placeTop = (): void => {
    root.style.setProperty("--moxi-side-top", `${body.getBoundingClientRect().top + body.clientTop}px`);
  };
  const watch = new ResizeObserver(() => {
    placeTop();
    // The strip fits its pins to the frame's height.
    if (hasKinds() && body.clientHeight !== frameHeight) draw();
  });

  function ensureSides(): void {
    if (leftAside !== null) return;
    leftAside = sideEl("left");
    rightAside = sideEl("right");
    backdrop = el("div");
    backdrop.className = "moxi-panel-backdrop";
    backdrop.hidden = true;
    label = el("div");
    label.className = "moxi-strip-label";
    label.setAttribute("role", "tooltip");
    label.setAttribute("aria-hidden", "true");
    label.hidden = true;
    area.before(leftAside);
    body.append(rightAside, backdrop, label);
    watch.observe(body);
    leftButton.setAttribute("aria-controls", leftAside.id);
    rightButton.setAttribute("aria-controls", rightAside.id);
  }

  function releaseSides(): void {
    if (leftAside === null) return;
    // A block can report again as it moves to the holding area, drawing the sides again.
    const parts = [leftAside, rightAside, backdrop, label];
    leftAside = null;
    rightAside = null;
    backdrop = null;
    label = null;
    labelButton = null;
    watch.disconnect();
    root.style.removeProperty("--moxi-side-top");
    for (const item of seated.values()) {
      if (item.host.parentNode !== held) held.append(item.host);
    }
    if (pinned.started && pinned.element.parentNode !== held) held.append(pinned.element);
    for (const part of parts) part?.remove();
  }

  function placeToggle(button: HTMLButtonElement, side: Side, show: boolean): void {
    if (!show) {
      button.remove();
      return;
    }
    if (button.isConnected) return;
    if (side === "left") top.insertBefore(button, top.firstChild);
    else settings.after(button);
  }

  function paintSide(aside: HTMLElement, side: Side, pose: PageFrame["left"]["pose"], width: number): void {
    const strip = aside.querySelector(".moxi-strip") as HTMLElement;
    const open = aside.querySelector(".moxi-open") as HTMLElement;
    const sep = aside.querySelector(".moxi-sep") as HTMLElement;
    const items = stripItems(side);
    const key = JSON.stringify(items);
    if (aside.dataset.strip !== key) {
      aside.dataset.strip = key;
      const previous = [...strip.querySelectorAll("button")];
      const keep = side === "left" && (hasKinds() || previous.some((button) => button.dataset.item === "ui:pinned"));
      if (!keep) showLabel(side, null);
      const focused = keep ? previous.find((button) => button === document.activeElement) : undefined;
      const tab = focused ?? previous.find((button) => button.tabIndex === 0);
      const at = tab === undefined ? 0 : previous.indexOf(tab);
      const keptAt = keep ? items.findIndex((entry) => entry.id === tab?.dataset.item) : -1;
      const nextAt = keptAt >= 0 ? keptAt : Math.min(at, items.length - 1);
      const buttons = items.map((entry, index) => {
        let button = keep ? previous.find((item) => item.dataset.item === entry.id) : undefined;
        if (button === undefined) {
          const made = el("button");
          made.type = "button";
          made.className = "moxi-strip-item";
          made.dataset.item = entry.id;
          for (const name of ["pointerenter", "focus"]) made.addEventListener(name, () => showLabel(side, made));
          for (const name of ["pointerleave", "blur"]) made.addEventListener(name, () => showLabel(side, null));
          button = made;
        }
        button.tabIndex = index === nextAt ? 0 : -1;
        button.setAttribute("aria-label", entry.name ?? (entry.count > 0 ? `${entry.label}, ${entry.count}` : entry.label));
        button.toggleAttribute("data-pin", entry.pin === true);
        button.toggleAttribute("data-counted", entry.count > 0);
        button.replaceChildren();
        if (entry.icon === "diamond") button.append(diamond());
        else if (entry.icon !== "") button.append(glyph(entry.icon));
        if (entry.text !== undefined) button.append(el("span", entry.text));
        if (entry.mark !== undefined && entry.mark !== "") {
          const mark = document.createElement("moxi-ui-mark");
          mark.setAttribute("plain", "");
          mark.setAttribute("state", entry.mark);
          mark.className = "moxi-strip-mark";
          button.append(mark);
        }
        if (entry.count > 0) {
          const badge = el("span", stripCount(entry.count));
          badge.className = "moxi-strip-count";
          if (entry.waits) badge.dataset.waits = "";
          button.append(badge);
        }
        button.onclick = () => {
          if (entry.filter !== null) {
            filter = entry.filter;
            feed.setFilter(entry.filter);
          }
          onToggle(side, true);
          entry.opens?.();
        };
        return button;
      });
      if (keep) {
        arrangeChildren(strip, buttons);
        if (focused !== undefined && !strip.contains(focused)) buttons[nextAt]?.focus();
        if (label?.dataset.side === side && !strip.contains(labelButton)) showLabel(side, null);
      } else strip.replaceChildren(...buttons);
    }
    const mine = sections.filter((item) => item.side === side);
    const blocks = JSON.stringify(mine.map((item) => [item.id, item.title, item.icon]));
    if (side === "right") {
      if (open.firstChild !== feed.element) open.replaceChildren(feed.element);
    } else if (aside.dataset.sections !== `${hasKinds()}${blocks}`) {
      aside.dataset.sections = `${hasKinds()}${blocks}`;
      open.replaceChildren(...(hasKinds() ? [pinned.element] : []), ...mine.map(sectionBlock));
      if (!hasKinds()) pinned.element.remove();
    }
    aside.hidden = pose === "none";
    aside.dataset.pose = pose;
    aside.style.width = pose === "none" ? "" : `${width}px`;
    if (pose !== "strip" && label?.dataset.side === side) showLabel(side, null);
    strip.hidden = pose !== "strip";
    if (pose === "strip" && labelButton?.hasAttribute("data-pin") && strip.contains(labelButton)) {
      showLabel(side, labelButton);
    }
    open.hidden = pose === "strip" || pose === "none";
    sep.hidden = pose === "strip" || pose === "none";
    sep.setAttribute("aria-valuenow", String(kept[side].width));
  }

  function showNeeds(number: number): void {
    rightCount.replaceChildren();
    if (number <= 0) {
      rightCount.hidden = true;
      return;
    }
    rightCount.hidden = false;
    rightCount.append(diamond(), document.createTextNode(String(number)));
  }

  function applyReserve(laid: PageFrame, drawn: boolean): void {
    if (!drawn) {
      panel.style.paddingRight = "";
      return;
    }
    const reserve = optionsReserve(optionsWidth, laid.right.takes);
    const extra = columnMoves(laid.pageArea, reserve, optionsClear) ? reserve : 0;
    panel.style.paddingRight = extra > 0 ? `${32 + extra}px` : "";
  }

  function publish(laid: PageFrame, home: boolean, rightFilled: boolean): void {
    setShowsState({
      home, rightPose: laid.right.pose, optionsOpen: optionsWidth > 0, filter, rightFilled,
    });
  }

  function closeOver(): boolean {
    if (current === null) return false;
    let changed = false;
    for (const side of ["left", "right"] as const) {
      if (current[side].pose !== "over") continue;
      session[side] = false;
      if (window.innerWidth >= DOCK_FROM) kept[side].open = false;
      changed = true;
    }
    if (!changed) return false;
    if (window.innerWidth >= DOCK_FROM) save();
    draw();
    return true;
  }

  function draw(): void {
    const home = onHome();
    const fill = {
      left: home && (sections.some((item) => item.side === "left") || hasKinds()),
      right: home && sections.some((item) => item.side === "right"),
    };
    const windowPx = window.innerWidth;
    if (windowKind(windowPx) !== kind) {
      kind = windowKind(windowPx);
      session = { left: null, right: null };
    }
    const laid = layout(windowPx, kept, intent(windowPx, kept, session), fill);
    current = laid;
    const drawn = laid.left.pose !== "none" || laid.right.pose !== "none";
    const withSides = root.hasAttribute("data-panels");
    // At a breakpoint, the browser can lay out the new width before the resize event.
    const scrollTop = withSides === drawn ? null : windowPx !== lastWidth ? lastScrollTop : readScrollTop();
    lastWidth = windowPx;
    if (withSides !== drawn) root.toggleAttribute("data-panels", drawn);
    if (!drawn) {
      pinned.setOpen(false);
      releaseSides();
      placeToggle(leftButton, "left", false);
      placeToggle(rightButton, "right", false);
    } else {
      ensureSides();
      if (laid.left.pose !== "none" && hasKinds()) pinned.start();
      pinned.setOpen(laid.left.pose === "docked" || laid.left.pose === "over");
      paintSide(leftAside as HTMLElement, "left", laid.left.pose, laid.left.width);
      paintSide(rightAside as HTMLElement, "right", laid.right.pose, laid.right.width);
      if (backdrop !== null) backdrop.hidden = !laid.backdrop;
      placeTop();
      placeToggle(leftButton, "left", laid.left.pose !== "none");
      placeToggle(rightButton, "right", laid.right.pose !== "none");
      leftButton.setAttribute("aria-expanded", String(laid.left.pose === "docked" || laid.left.pose === "over"));
      rightButton.setAttribute("aria-expanded", String(laid.right.pose === "docked" || laid.right.pose === "over"));
      showNeeds(needs);
    }
    applyReserve(laid, drawn);
    if (scrollTop !== null) {
      if (drawn) panel.scrollTop = scrollTop;
      else window.scrollTo(window.scrollX, scrollTop);
      rememberScroll();
    }
    publish(laid, home, fill.right);
    window.dispatchEvent(new CustomEvent(FRAME_EVENT));
  }

  bindOpen((section) => {
    const home = onHome();
    const rightFilled = sections.some((item) => item.side === "right");
    if (!canOpen({ home, rightFilled, windowPx: window.innerWidth, optionsOpen: optionsWidth > 0 })) return false;
    session.right = true;
    if (window.innerWidth >= DOCK_FROM) {
      kept.right.open = true;
      save();
    }
    filter = section;
    feed.setFilter(section);
    draw();
    feed.focus();
    return true;
  });

  root.addEventListener("moxi-panels-options", (event) => {
    const { detail } = event as CustomEvent;
    const next = readSide(detail);
    const clear = typeof detail?.clear === "number" ? detail.clear : CLEAR_PX;
    if (next === optionsWidth && clear === optionsClear) return;
    optionsWidth = next;
    optionsClear = clear;
    if (current !== null) applyReserve(current, root.hasAttribute("data-panels"));
    const home = onHome();
    publish(current ?? layout(window.innerWidth, kept, intent(window.innerWidth, kept, session), {
      left: false, right: false,
    }), home, sections.some((item) => item.side === "right"));
  });
  addEventListener(SECTIONS_EVENT, (event) => {
    const read = readSections((event as CustomEvent).detail);
    if (read === null) return;
    seeded = read.sections;
    gather();
    draw();
  });
  // Home's senders: the list takes them, Home gets the count back before the dispatch
  // returns, and the right side draws the same count in the same task.
  let painting = false;
  addEventListener(SENDERS_EVENT, (event) => {
    const detail = (event as CustomEvent).detail as { senders?: unknown; count?: Count | null } | null;
    const handed = readHanded(detail);
    if (detail === null || handed === null) return;
    list.take(handed);
    count = list.count();
    detail.count = count;
    feed.setNeeds(count, list.heard);
    const next = list.heard ? count.needs : 0;
    if (next === needs || painting) {
      needs = next;
      return;
    }
    needs = next;
    painting = true;
    queueMicrotask(() => {
      painting = false;
      draw();
    });
  });
  document.addEventListener("keydown", (event) => {
    // The Pinned finder takes Escape in its window handler.
    if (event.key !== "Escape" || event.defaultPrevented || optionsWidth > 0 || pinned.finderOpen) return;
    if (!closeOver()) return;
    event.preventDefault();
  });
  document.addEventListener("keydown", (event) => {
    if (event.defaultPrevented || event.isComposing) return;
    const path = event.composedPath();
    const focus = path[0] instanceof Element ? path[0] : null;
    const key = panelKey(event, { on: keysOn(document.documentElement.dataset.panelKeys),
                                  typing: isTextField(focus) });
    if (key === null || inModal(path) || hasHiddenFocus(focus)) return;
    if (key === "pin") {
      if (!pinned.pinKey(path)) {
        const control = rowPin(path);
        if (typeof control?.toggle !== "function") return;
        void control.toggle();
      }
    } else if (!onSideKey(key)) {
      return;
    }
    event.preventDefault();
  });
  document.addEventListener("click", (event) => {
    const target = event.target as Node | null;
    if (target === null) return;
    if (leftButton.contains(target) || rightButton.contains(target)) return;
    if (leftAside?.contains(target) || rightAside?.contains(target)) return;
    closeOver();
    // Before the page's own handlers, so a click that opens a side doesn't close it again.
  }, { capture: true });
  return { draw, seat };
}

/** The side panels where none are mounted: nothing to seat or draw. */
const NO_SIDES = { draw: (): void => {}, seat: (): void => {} };

export function boot(deps: ShellDeps): void {
  const root = document.getElementById("moxi-shell") as HTMLElement;
  const top = root.querySelector(".moxi-top") as HTMLElement;
  const band = root.querySelector("#moxi-pages") as HTMLElement;
  const button = root.querySelector("#moxi-pages-button") as HTMLButtonElement;
  const settings = root.querySelector("#moxi-settings") as HTMLAnchorElement;
  const panel = root.querySelector("#moxi-panel") as HTMLElement;
  const notice = root.querySelector("#moxi-notice") as HTMLElement;
  const reads = root.querySelector("#moxi-reads") as HTMLElement;
  const status = root.querySelector("#moxi-status") as HTMLElement;
  const choices = root.querySelector("#moxi-review") as HTMLElement | null;
  const windowName = root.querySelector("#moxi-window-name") as HTMLElement;
  const back = root.querySelector("#moxi-back-into") as HTMLButtonElement;
  // On the phone no side panel is mounted, at any width: Home counts for itself there.
  const sides = deps.gateway ? NO_SIDES : mountPanels(root, top, panel, settings, deps);
  let shown = "";
  let signedIn = true;
  // The module whose page is placed, or is being placed, in the panel; null for none.
  let placing: string | null = null;
  let reviews = 0;
  let pageTitle: string | null = null;
  let seq = 0;
  // Whether a review read is out whose answer will place the line, and whether a draw of
  // the panel waits for it.
  let reading = false;
  let waiting = false;

  const { gate } = deps;

  const signature = (): string => {
    const at = where(location.pathname);
    return panelSignature(at, deps.modules(), at !== null && deps.installed(at.module),
                          at !== null && deps.known(at.module), deps.gateway);
  };

  /** On the phone, the line under the top line: its own words, then the sentence of the
   * page shown (`phoneLine`). At the desk, or signed out, it is hidden. */
  const drawReads = (): void => {
    const parts = deps.gateway && signedIn
      ? readsParts(readsLineShown(deps.acts, placing, deps.modules()), sentence.text) : [];
    reads.replaceChildren(...parts.flatMap((part, at) => {
      const span = el("span", part.text);
      span.dataset.line = part.line;
      return at === 0 ? [span] : [" ", span];
    }));
    reads.hidden = parts.length === 0;
  };
  const sentence = new PageSentence(drawReads);
  deps.setPhoneLine((page, text) => sentence.take(page, text));

  /** The panel changes: an older draw's answer is dropped, and no page's sentence stands. */
  const changed = (): void => {
    seq += 1;
    placing = null;
    sentence.hold(null);
    drawReads();
  };

  const say = (title: string, ...lines: string[]): void => {
    changed();
    const box = el("section");
    box.className = "moxi-message";
    box.append(el("h1", title), ...lines.map((line) => el("p", line)));
    panel.replaceChildren(box);
    name(null);
  };

  /** Whether the URL names the window form. */
  const inWindowForm = (): boolean => where(location.pathname)?.windowed === true;

  /** The top line's name for the page, with its caret; `Pages` when none is shown. In the
   * window form, the line naming the page and the item. */
  const name = (title: string | null): void => {
    pageTitle = title;
    const caret = el("span", "▾");
    caret.className = "moxi-caret";
    caret.setAttribute("aria-hidden", "true");
    button.replaceChildren(title ?? "Pages", caret);
    const inWindow = inWindowForm();
    root.toggleAttribute("data-window", inWindow);
    button.hidden = inWindow;
    windowName.hidden = back.hidden = !inWindow;
    windowName.textContent = windowLine(title, windowItem);
    const item = inWindow ? (windowItem ?? "").trim() : "";
    document.title = title === null ? "Moxi" : item === "" ? `${title} - Moxi` : `${item} - ${title} - Moxi`;
  };
  windowDrawn = () => name(pageTitle);

  const showStatus = (): void => {
    const at = where(location.pathname);
    const state = at === null ? null : deps.state(at.module);
    if (state !== null && state.state === "down" && at !== null) {
      status.textContent = `${at.module}'s page server is down${state.detail ? `: ${state.detail}` : ""}.`;
      status.hidden = false;
    } else {
      status.hidden = true;
    }
  };

  /** The install choices' line, from a fresh review; an older read's answer is dropped, and
   * a read that fails reads as none to review. On the phone, which has no Settings page, it
   * never shows. A draw asked while the read is out (`renderPanel`) is made once the line
   * is in its place. */
  const showReview = async (): Promise<void> => {
    if (choices === null || deps.gateway) return;
    reviews += 1;
    const mine = reviews;
    reading = true;
    const line = reviewLine(await deps.review().catch(() => null));
    if (mine !== reviews) return;
    reading = false;
    if (line === null) {
      choices.hidden = true;
      choices.replaceChildren();
    } else {
      const link = el("a", line.text);
      link.href = `/m/ui/${line.route}`;
      link.dataset.module = "ui";
      link.dataset.route = line.route;
      choices.replaceChildren(link);
      choices.hidden = false;
    }
    if (waiting) {
      waiting = false;
      void drawPanel();
    }
  };

  /** Draws the panel for the address shown: at once with no review out, as on the phone,
   * which reads none; while one is out, once its line is in its place. The panel waiting
   * is emptied at once, so nothing of the page left, or of the one opened, is there to be
   * seen, pressed or measured before the line is. Every draw comes through here. */
  const renderPanel = (): void => {
    if (!reading) {
      void drawPanel();
      return;
    }
    if (waiting) return;
    waiting = true;
    changed();
    panel.replaceChildren();
    name(topName(deps.gateway, where(location.pathname), deps.modules()));
  };

  const drawPanel = async (): Promise<void> => {
    shown = signature();
    gate.markDrawn();
    showStatus();
    const at = where(location.pathname);
    if (at === null) {
      say("Nothing is here", "Open a page from the top line.");
      return;
    }
    const { module, route } = at;
    if (!deps.installed(module)) {
      if (deps.known(module)) {
        say(`${module} is not working`, `${module} is installed but can't be loaded. Run moxi doctor ${module} to see why.`);
      } else {
        say(`No module named ${module}`, `No module named ${module} is installed.`);
      }
      return;
    }
    const item = deps.modules().find((mod) => mod.name === module);
    if (item?.page == null) {
      say(`${module} has no panel`, item?.refused ? `Its panel can't be shown: ${item.refused}.`
        : `${module} declares no panel.`);
      return;
    }
    if (atDeskOnly(deps.gateway, item)) {
      changed();
      const line = el("p", deskLine(item.page.title));
      line.dataset.line = "desk";
      const home = el("a", "Home");
      home.href = "/m/ui/";
      home.dataset.module = "ui";
      home.dataset.route = "";
      const bar = el("div");
      bar.className = "moxi-bar";
      bar.append(home);
      const box = el("section");
      box.className = "moxi-message moxi-desk";
      box.append(line, bar);
      panel.replaceChildren(box);
      name(topName(deps.gateway, at, deps.modules()));
      return;
    }
    changed();
    const mine = seq;
    placing = module;
    drawReads();
    panel.replaceChildren();
    name(topName(deps.gateway, at, deps.modules()));
    const url = item.page.url;
    // The page is held before it connects, so it may set its sentence while connecting.
    const made = (element: Element): void => {
      if (mine === seq) sentence.hold(element);
    };
    // A script that did not load may be a start that failed: the proxy answers its 502
    // with the exit and the log, and a second fetch within 10 s gets the same answer
    // with no new start.
    const load = await loadPanel(module, () => deps.place(panel, module, "page", { route }, made),
                                 () => scriptFailure(module, url), () => mine === seq);
    if (load !== null && "error" in load) say(load.error.title, ...load.error.lines);
  };

  // On the phone the band ends with its foot: the phone's name, read once at boot, and
  // `Sign out`, the band's last stop.
  let phoneName: string | null = null;
  let notSignedOut: string | null = null;
  const signOut = el("button", "Sign out");
  signOut.type = "button";
  signOut.className = "moxi-signout";
  const foot = (): HTMLElement => {
    const box = el("div");
    box.className = "moxi-pages-foot";
    const line = phoneFoot(phoneName);
    if (line !== null) {
      const named = el("p", line);
      named.dataset.line = "phone";
      box.append(named);
    }
    box.append(signOut);
    if (notSignedOut !== null) {
      const line = el("p", notSignedOut);
      line.dataset.line = "not-signed-out";
      box.append(line);
    }
    return box;
  };

  const renderBand = (): void => {
    const at = where(location.pathname);
    const entries = bandEntries(deps.modules(), deps.gateway);
    const groups = GROUPS.map((group) => entries.filter((entry) => entry.group === group))
      .filter((items) => items.length > 0).map((items) => {
        const box = el("span");
        box.className = "moxi-pages-group";
        box.dataset.group = items[0].group;
        box.append(...items.map((entry) => {
          const link = el("a", entry.title);
          link.href = `/m/${entry.module}/${entry.route}`;
          link.dataset.module = entry.module;
          link.dataset.route = entry.route;
          // The name's words again, for shell.css to hold their width at 600.
          link.dataset.text = entry.title;
          if (isCurrent(entry, at)) link.setAttribute("aria-current", "page");
          return link;
        }));
        return box;
      });
    band.replaceChildren(...groups, ...(deps.gateway ? [foot()] : []));
    // On the Settings page and in the window form the top line's `Settings` is hidden,
    // and Tab skips it.
    settings.hidden = !settingsShown(deps.gateway, at) || at?.windowed === true;
  };

  // Wider than a phone the band stays as the person left it; at a phone's width it starts
  // hidden on every page.
  const narrow = matchMedia(NARROW_BAND);
  let chosen: string | null = null;
  try {
    chosen = localStorage.getItem(BAND_STORAGE);
  } catch {
    // A browser that keeps nothing shows the band; a hide holds until the next load.
  }
  const keepsChoice = (): boolean => !narrow.matches && !inWindowForm();
  const isOpen = (): boolean => !band.hidden;
  const setOpen = (open: boolean): void => {
    band.hidden = !open;
    bandShown = open && narrow.matches;
    button.setAttribute("aria-expanded", String(open));
    sides.draw();
  };
  /** Whether the band is open at a phone's width, where Escape, a click outside and a
   * focus a person moves outside close it and Tab walks it (`bandTab`). */
  const isOpenNarrow = (): boolean => isOpen() && narrow.matches;
  /** The band as the width and the person's choice leave it. */
  const settle = (): void => setOpen(bandStartsShown(chosen, narrow.matches, inWindowForm()));
  let wasNarrow = narrow.matches;
  const settleWidth = (): boolean => {
    if (wasNarrow === narrow.matches) return false;
    wasNarrow = narrow.matches;
    settle();
    return true;
  };
  narrow.addEventListener("change", settleWidth);
  addEventListener("resize", () => {
    if (settleWidth()) return;
    // Resize can reach the new width before the query does. Let its change settle
    // the band before drawing the sides and handing off the scroll.
    if (wasNarrow === (window.innerWidth <= PHONE_PX)) sides.draw();
  });

  const go = (): void => {
    sides.seat();
    settle();
    renderBand();
    renderPanel();
    sides.draw();
  };

  // A link marked with its module, the shell's own or one a page draws in its shadow
  // root, moves within the document, through the gate.
  root.addEventListener("click", (event) => {
    const link = event.composedPath().find((node): node is HTMLAnchorElement =>
      node instanceof HTMLAnchorElement && node.matches("a[data-module]")) ?? null;
    if (link === null || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    const picked = band.contains(link);
    gate.move(() => {
      if (link.pathname !== location.pathname) history.pushState(null, "", link.pathname);
      go();
      // The band is drawn again, so the picked name is gone: the picked page's new name
      // takes the focus, or, where the move hid the band, the button that opened it.
      if (!picked) return;
      const current = band.hidden ? null : band.querySelector<HTMLAnchorElement>("a[aria-current=page]");
      (current ?? button).focus();
    });
  });
  // The person's show or hide wider than a phone is kept for the next load; an open or a
  // close at a phone's width is not.
  button.addEventListener("click", () => {
    const open = !isOpen();
    if (keepsChoice()) {
      chosen = open ? "shown" : "hidden";
      try {
        localStorage.setItem(BAND_STORAGE, chosen);
      } catch {
        // Kept for this load only.
      }
    }
    setOpen(open);
  });
  back.textContent = BACK_INTO;
  back.addEventListener("click", () => {
    const at = where(location.pathname);
    if (at === null || !at.windowed) return;
    gate.move(() => {
      const opener = window.opener as Window | null;
      if (opener !== null && !opener.closed) {
        try {
          if (opener.location.origin === location.origin) {
            opener.postMessage(backInto(at.module, at.route), location.origin);
            opener.focus();
            window.close();
            return;
          }
        } catch {
          // An opener of another origin: open the page here.
        }
      }
      location.assign(pagePathOf(location.pathname));
    });
  });
  // At a phone's width the opened band closes on Escape, which hands the focus back to its
  // button, and on a click or a focus that lands outside the top line and the band. Tab
  // walks it in the order it is seen (`bandTab`). Wider, the shown band takes none of these.
  //
  // A focus closes it only when a person's key or press moved it: the browser moves the
  // focus for a Tab or a press in the same task as the keydown or the press, and `byPerson`
  // holds from that input to the first focus after it or the next task, whichever comes
  // first. A focus a page moves by itself, such as Home's launch box taking the caret as it
  // arrives, leaves the band the person opened open.
  let byPerson = false;
  const input = (event: Event): void => {
    if (!event.isTrusted || byPerson) return;
    byPerson = true;
    setTimeout(() => { byPerson = false; });
  };
  for (const kind of ["keydown", "pointerdown", "mousedown"]) document.addEventListener(kind, input, true);
  const outside = (event: Event): void => {
    const target = event.target as Node | null;
    if (isOpenNarrow() && target !== null && !top.contains(target) && !band.contains(target)) setOpen(false);
  };
  document.addEventListener("click", outside);
  document.addEventListener("focusin", (event) => {
    if (!byPerson) return;
    byPerson = false;
    outside(event);
  });
  document.addEventListener("keydown", (event) => {
    if (!isOpenNarrow()) return;
    if (event.key === "Escape") {
      // The band is the top-most thing open: this Escape closes it and nothing under it.
      event.preventDefault();
      setOpen(false);
      button.focus();
      return;
    }
    // Option-Tab is how Safari on macOS walks links, so the band takes it as Tab; Alt+Tab
    // elsewhere is the system's window switch and never reaches the page.
    if (event.key !== "Tab" || event.ctrlKey || event.metaKey) return;
    const names = [...band.querySelectorAll<HTMLElement>("a, button")];
    const on = document.activeElement;
    const at = names.indexOf(on as HTMLElement);
    const from: TabFrom = on === button ? "button" : on === settings ? "settings" : at >= 0 ? at : null;
    const move = bandTab(from, names.length, event.shiftKey, !settings.hidden);
    if (move === null) return;
    if (move === "close") {
      setOpen(false);
      return;
    }
    event.preventDefault();
    ({ first: names[0], last: names[names.length - 1], button, settings })[move].focus();
  });
  const redraw = (): void => { renderPanel(); };
  addEventListener("popstate", () => gate.onPopstate(go));
  // While a page holds, the browser's own prompt covers a load of another document.
  // An ended session's way to the sign-in page passes it: nothing held can be sent.
  let leaving = false;
  addEventListener("beforeunload", (event) => {
    if (gate.held && !leaving) event.preventDefault();
  });
  /** On the phone, an ended session: no old rows stay in view, and the sign-in page takes
   * this one's place in the history. */
  const toSignIn = (): void => {
    if (leaving) return;
    leaving = true;
    changed();
    panel.replaceChildren();
    location.replace(signInPath(freshN()));
  };
  let signingOut = false;
  signOut.addEventListener("click", () => {
    if (signingOut) return;
    signingOut = true;
    notSignedOut = null;
    renderBand();
    signOut.focus();
    void deps.signOut().then((status) => {
      signingOut = false;
      notSignedOut = signOutLine(status, location.hostname);
      if (notSignedOut === null) {
        toSignIn();
        return;
      }
      // The band stays open, with the line under Sign out.
      renderBand();
      signOut.focus();
    });
  });
  deps.setNavigator(go);
  // Each event that reads the review again starts the read before it asks for a draw, so
  // the draw waits for its line.
  deps.onModules(() => {
    drawReads();
    sides.seat();
    sides.draw();
    renderBand();
    void showReview();
    gate.refresh(signature() !== shown, redraw);
  });
  addEventListener(REVIEW_EVENT, () => { void showReview(); });
  deps.onState(showStatus);
  // On the phone the way back in is the gateway's sign-in page, with a new `n` each time
  // so no cached answer serves it.
  const signIn = el("a", "Sign in");
  if (deps.gateway) {
    signIn.href = `/signin?n=${freshN()}`;
    signIn.addEventListener("click", () => { signIn.href = `/signin?n=${freshN()}`; });
    notice.replaceChildren("This phone is signed out of Moxi. ", signIn);
  }
  deps.onSession((isSignedIn) => {
    if (deps.gateway) signIn.href = `/signin?n=${freshN()}`;
    if (deps.gateway && !isSignedIn) {
      toSignIn();
      return;
    }
    notice.hidden = isSignedIn;
    signedIn = isSignedIn;
    drawReads();
    if (!isSignedIn) return;
    void showReview();
    gate.refresh(true, redraw);
  });
  // First under the top line, the phone's page says whether it only reads there.
  drawReads();
  name(topName(deps.gateway, where(location.pathname), deps.modules()));
  settle();
  renderBand();
  if (deps.gateway) {
    void deps.phoneName().then((named) => {
      if (named === null) return;
      phoneName = named;
      renderBand();
    });
  }
  void showReview();
  renderPanel();
  sides.seat();
  sides.draw();
}
