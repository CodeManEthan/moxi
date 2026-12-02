// The parts of the shell's window form that need no document: its address, the name a
// pop-out's window is opened under, and the message `Back into the page` sends.
//
// A page's route opened in the window form is `/w/<module>/<route>`, the same route as
// the page's `/m/<module>/<route>`, so a reload or a link opens it in that form again.

import { NAME } from "./rules.ts";

/** The words of the window form's way back. */
export const BACK_INTO = "Back into the page";

/** The window's size a pop-out asks for, in px. */
export const POP_OUT_WIDTH_PX = 1180;
export const POP_OUT_HEIGHT_PX = 860;

/** What `Back into the page` posts to the window that opened the pop-out. */
export interface BackInto {
  moxi: "back-into";
  module: string;
  route: string;
}

/** The module, route and form the URL path names: `/m/<module>/<route>` is the page,
 * `/w/<module>/<route>` the page in the window form. Null for any other path. */
export function where(pathname: string): { module: string; route: string; windowed: boolean } | null {
  const match = /^\/([mw])\/([^/]+)\/(.*)$/.exec(pathname);
  if (match === null || !NAME.test(match[2])) return null;
  return { module: match[2], route: match[3], windowed: match[1] === "w" };
}

/** The window form's path for a page path `/m/<module>/<rest>`; any other path as given. */
export function windowPath(pagePath: string): string {
  return pagePath.startsWith("/m/") ? `/w/${pagePath.slice(3)}` : pagePath;
}

/** The page's own path for a window form's path `/w/<module>/<rest>`; any other path as
 * given. */
export function pagePathOf(windowPath: string): string {
  return windowPath.startsWith("/w/") ? `/m/${windowPath.slice(3)}` : windowPath;
}

/** The name a pop-out's window is opened under: one per module and route, so popping
 * out the same thing again comes back to its window. */
export function windowName(module: string, route: string): string {
  return `moxi-${module}-${route}`.replace(/[^A-Za-z0-9_-]+/g, "-");
}

/** The message `Back into the page` posts for `module`'s `route`. */
export function backInto(module: string, route: string): BackInto {
  return { moxi: "back-into", module, route };
}

/** The module and route a message names when it is `Back into the page`'s; null for any
 * other message. */
export function readBackInto(data: unknown): { module: string; route: string } | null {
  if (typeof data !== "object" || data === null) return null;
  const said = data as Record<string, unknown>;
  if (said.moxi !== "back-into" || typeof said.module !== "string" || !NAME.test(said.module)) return null;
  if (typeof said.route !== "string") return null;
  return { module: said.module, route: said.route };
}

/** The window form's line: the page's name and the item it reads. */
export function windowLine(page: string | null, item: string | null): string {
  const name = page ?? "";
  const what = (item ?? "").trim();
  if (what === "") return name;
  return name === "" ? what : `${name} › ${what}`;
}
