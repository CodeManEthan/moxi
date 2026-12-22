// The shell document's own script, run by client.js in the one document: the top line,
// the band of pages and the panel for the URL. The band lies under the top line and moves
// the page down. Wider than a phone it is shown until the person hides it with the top
// line's page name, and the browser keeps that choice; at a phone's width it starts hidden
// on every page, the name opens it, and a pick, Escape, or a click or focus outside it
// hides it again. For `/m/<module>/<route>` it places `<moxi-<module>-page
// route="<route>">`. Moving between panels is `history.pushState`; the push stream and the
// top line stay. Everything is built with DOM calls and text nodes, never HTML strings. On
// the phone it hides Settings, which only the desk reaches, and its signed-out notice
// links to the gateway's sign-in page. Every move off the panel runs through the gate
// (`hold-model.ts`), so a page that holds is asked first.
// At the desk, while some module's install choice is unanswered, one line before the page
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

import type { ComponentInfo } from "./client.ts";
import type { Gate } from "./hold-model.ts";
import { freshN } from "./passkey.ts";
import type { UpstreamState } from "./push.ts";
import { placeOnceMore, scriptFailure } from "./place-model.ts";
import type { Named } from "./place-model.ts";
import { REVIEW_EVENT, reviewLine } from "./review-model.ts";
import type { Review } from "./review-model.ts";
import { BACK_INTO, backInto, pagePathOf, where as whereIn, windowLine } from "./window-model.ts";

/** One installed module as the band sees it. */
export interface PanelModule {
  name: string;
  /** Its component named `page`, when the shell can place it. */
  page: ComponentInfo | null;
  /** Why its `page` was refused, when it was. */
  refused: string | null;
}

/** What the shell takes from client.js. */
export interface ShellDeps {
  /** The page came through the gateway, on the phone. */
  gateway: boolean;
  installed(module: string): boolean;
  known(module: string): boolean;
  place(host: Element, module: string, name: string, attrs?: Record<string, string>): Promise<Element | null>;
  modules(): PanelModule[];
  onModules(fn: () => void): void;
  onSession(fn: (signedIn: boolean) => void): void;
  onState(fn: (state: UpstreamState) => void): void;
  state(module: string): UpstreamState | null;
  setNavigator(fn: (module: string, route: string) => void): void;
  /** The gate every move off the panel runs through, and a page's hold on it. */
  gate: Gate;
  /** The unanswered install choices (`GET /m/ui/api/settings/review`); null when the read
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
export const NARROW_BAND = "(max-width: 720px)";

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

/**
 * Whether `route` is Home, including an address that opens Home's box in one state
 * (`box/resume/<id>`, `box/name/<id>`, `box/project/<id>`). The launcher owns that
 * address and what the box does with it. The shell only has to treat the path as Home,
 * and does not import the launcher. One segment after the state, as the address is cut.
 */
export function isHomeRoute(route: string): boolean {
  const bare = route.replace(/\/+$/, "");
  return bare === "" || /^box\/(resume|name|project)\/[^/]+$/.test(bare);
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
 * line holds it.
 */
export function bandEntries(modules: PanelModule[]): BandEntry[] {
  const present = new Set(modules.map((item) => item.name));
  const shown = (page: ComponentInfo): boolean => !(page.band_unless ?? []).some((name) => present.has(name));
  const pages = modules.filter((item) => item.name !== "ui" && item.page !== null && shown(item.page)).map((item) => {
    const page = item.page as ComponentInfo;
    const group: Group = page.group === "daily" ? "daily" : "setup";
    return { module: item.name, route: "", title: page.title, group,
             order: typeof page.order === "number" ? page.order : 500 };
  }).sort((a, b) => a.order - b.order || (a.title < b.title ? -1 : a.title > b.title ? 1 : 0)
                    || (a.module < b.module ? -1 : 1));
  const of = (group: Group): BandEntry[] => pages.filter((item) => item.group === group)
    .map(({ module, route, title }) => ({ module, route, title, group }));
  return [{ module: "ui", route: "", title: "Home", group: "daily" }, ...of("daily"),
          ...of("setup"), { module: "ui", route: "modules", title: "Modules", group: "setup" }];
}

/** Whether the band's `entry` is the page at `at`. Modules is current on `modules` and
 * every route under it. No entry is current on a settings route, or on a route of the
 * shell's own that is neither Home nor Modules. */
export function isCurrent(entry: { module: string; route: string }, at: { module: string; route: string } | null): boolean {
  if (at === null || at.module !== entry.module) return false;
  if (entry.module !== "ui") return true;
  const route = at.route.replace(/\/+$/, "");
  if (entry.route === "" && isHomeRoute(route)) return true;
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
    if (isHomeRoute(route)) return "Home";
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
 * page's name and the module's page facts, not the full path, so an address a page
 * writes for itself is still the panel placed.
 */
export function panelSignature(at: { module: string; route: string } | null, modules: PanelModule[],
                               installed: boolean, known: boolean): string {
  if (at === null) return "none";
  const item = modules.find((mod) => mod.name === at.module);
  return JSON.stringify([at.module, pageName(at, modules), installed, known, item?.page?.url ?? "",
                         item?.page?.contract ?? "", item?.page?.title ?? "", item?.refused ?? ""]);
}

/** Where the focus is when Tab is pressed with the band open: the page-name button,
 * `Settings`, the band's name at that index, or elsewhere (null). */
export type TabFrom = "button" | "settings" | number | null;

/** What the shell does with that Tab: focus the band's first or last name, the button or
 * `Settings`; close the band and leave the Tab to the browser; or nothing (null). */
export type TabMove = "first" | "last" | "button" | "settings" | "close" | null;

/**
 * Keeps Tab with the band opened at a phone's width in the order it is seen, the band's
 * `names` names between the page-name button and `Settings` (`back` for Shift+Tab). From
 * the band's last name Tab goes to `Settings`, or with `Settings` hidden closes the band;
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
  let shown = "";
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
                          at !== null && deps.known(at.module));
  };

  const say = (title: string, ...lines: string[]): void => {
    seq += 1;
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
    seq += 1;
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
    seq += 1;
    const mine = seq;
    panel.replaceChildren();
    name(topName(deps.gateway, at, deps.modules()));
    const url = item.page.url;
    // A script that did not load may be a start that failed: the proxy answers its 502
    // with the exit and the log, and a second fetch within 10 s gets the same answer
    // with no new start.
    const load = await loadPanel(module, () => deps.place(panel, module, "page", { route }),
                                 () => scriptFailure(module, url), () => mine === seq);
    if (load !== null && "error" in load) say(load.error.title, ...load.error.lines);
  };

  const renderBand = (): void => {
    const at = where(location.pathname);
    const entries = bandEntries(deps.modules());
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
          if (isCurrent(entry, at)) link.setAttribute("aria-current", "page");
          return link;
        }));
        return box;
      });
    band.replaceChildren(...groups);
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
  };
  /** Whether the band is open at a phone's width, where Escape, a click outside and a
   * focus a person moves outside close it and Tab walks it (`bandTab`). */
  const isOpenNarrow = (): boolean => isOpen() && narrow.matches;
  /** The band as the width and the person's choice leave it. */
  const settle = (): void => setOpen(bandStartsShown(chosen, narrow.matches, inWindowForm()));
  narrow.addEventListener("change", settle);

  const go = (): void => {
    settle();
    renderBand();
    renderPanel();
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
    const names = [...band.querySelectorAll<HTMLAnchorElement>("a")];
    const on = document.activeElement;
    const at = names.indexOf(on as HTMLAnchorElement);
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
  addEventListener("beforeunload", (event) => {
    if (gate.held) event.preventDefault();
  });
  deps.setNavigator(go);
  // Each event that reads the review again starts the read before it asks for a draw, so
  // the draw waits for its line.
  deps.onModules(() => {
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
  deps.onSession((signedIn) => {
    if (deps.gateway) signIn.href = `/signin?n=${freshN()}`;
    notice.hidden = signedIn;
    reads.hidden = !deps.gateway || !signedIn;
    if (!signedIn) return;
    void showReview();
    gate.refresh(true, redraw);
  });
  // The phone's every page says, first under the top line, that it only reads there.
  reads.hidden = !deps.gateway;
  name(topName(deps.gateway, where(location.pathname), deps.modules()));
  settle();
  renderBand();
  void showReview();
  renderPanel();
}
