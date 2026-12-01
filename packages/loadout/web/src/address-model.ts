// The page's address and the filtered view's join, with no DOM so the Node tests drive
// them.
//
// The address is the route after `/m/loadout/`: `""` nothing open; `item/<section>/<kind>/<name>`
// an opened item; `global` the global file opened; `stray/<harness>/<name>` an unclaimed
// harness file; `kind/<section>/<kind>` a folded kind opened; `add/<kind>/<name>` Add opened
// on a file no section lists; `add` Add by name; `replace/<section>/<id>` a retired Replace
// address that the page maps to its item; `project/<key>` a project pane. `show/<text>` and
// `only/<lens>` precede that route and `as/<harness>` follows it. One thing is open at a time,
// and the page writes its address with `history.replaceState`.
//
// A part keeps letters, digits, `.`, `_`, `~`, `:`, `@` and `-` as they are and writes every
// other byte of its UTF-8 as `!` and two hex digits (`~/code/app` is `~!2Fcode!2Fapp`). So no
// address the page writes holds a `%`, which the shell refuses in a path it is asked to load:
// each one loads when it is reloaded, pasted or opened from a bookmark. A part read back is
// percent-decoded first, so a link that URI-encodes its parts opens the same thing.

import type { Project, Section, View } from "./feed.ts";
import { itemsView } from "./items-model.ts";
import type { GroupView } from "./items-model.ts";
import { placedView } from "./placed-model.ts";
import type { PlacedView, Problem } from "./placed-model.ts";
import { homeForm, kindFolded, kindWord, sectionWord } from "./words.ts";

export interface AddressOptions {
  show?: string;
  only?: "unused" | "claude";
  as?: string;
}

export type Address = (
  | { piece: "page" }
  | { piece: "item"; section: string; kind: string; name: string }
  | { piece: "global" }
  | { piece: "stray"; harness: string; name: string }
  | { piece: "kind"; section: string; kind: string }
  | { piece: "add"; kind: string | null; name: string | null }
  | { piece: "replace"; section: string; id: string }
  | { piece: "project"; key: string }) & AddressOptions;

export const NOTHING_OPEN: Address = { piece: "page" };

/** The bytes a part keeps as they are; the shell loads a path of these and `/`. */
const KEPT = /^[A-Za-z0-9._~:@-]$/;
const UTF8 = new TextEncoder();

/** `part` as the address writes it. */
export function encodePart(part: string): string {
  let out = "";
  for (const ch of part) {
    if (KEPT.test(ch)) out += ch;
    else for (const byte of UTF8.encode(ch)) out += `!${byte.toString(16).toUpperCase().padStart(2, "0")}`;
  }
  return out;
}

/** The part an address's `text` writes, or null when it writes none. */
export function decodePart(text: string): string | null {
  let plain: string;
  try {
    plain = decodeURIComponent(text);
  } catch {
    return null;
  }
  if (!/^(?:[^!]|![0-9A-Fa-f]{2})*$/.test(plain)) return null;
  const bytes: number[] = [];
  for (const piece of plain.split(/(![0-9A-Fa-f]{2})/)) {
    if (piece.startsWith("!")) bytes.push(parseInt(piece.slice(1), 16));
    else bytes.push(...UTF8.encode(piece));
  }
  try {
    return new TextDecoder("utf-8", { fatal: true }).decode(new Uint8Array(bytes));
  } catch {
    return null;
  }
}

function decoded(parts: readonly string[]): string[] | null {
  const out = parts.map(decodePart);
  return out.some((part) => part === null || part === "") ? null : out as string[];
}

/** The address a route names; a route naming nothing the page opens is the page. */
export function parseRoute(route: string): Address {
  const raw = route.replace(/^\/+|\/+$/g, "");
  const read = raw === "" ? [] : decoded(raw.split("/"));
  if (read === null) return NOTHING_OPEN;
  const parts = [...read];
  const options: AddressOptions = {};
  if (parts[0] === "show") {
    if (parts.length < 2) return NOTHING_OPEN;
    options.show = parts[1];
    parts.splice(0, 2);
  }
  if (parts[0] === "only") {
    if (parts[1] !== "unused" && parts[1] !== "claude") return NOTHING_OPEN;
    options.only = parts[1];
    parts.splice(0, 2);
  }
  if (parts.length >= 2 && parts.at(-2) === "as") {
    options.as = parts.at(-1);
    parts.splice(-2, 2);
  }
  const [head = "", ...args] = parts;
  let opened: Address | null = null;
  if (head === "" && args.length === 0) opened = { piece: "page" };
  if (head === "global" && args.length === 0) opened = { piece: "global" };
  if (head === "add" && args.length === 0) opened = { piece: "add", kind: null, name: null };
  if (head === "add" && args.length === 2) opened = { piece: "add", kind: args[0], name: args[1] };
  if (head === "item" && args.length === 3) {
    opened = { piece: "item", section: args[0], kind: args[1], name: args[2] };
  }
  if (head === "stray" && args.length === 2) opened = { piece: "stray", harness: args[0], name: args[1] };
  if (head === "kind" && args.length === 2) opened = { piece: "kind", section: args[0], kind: args[1] };
  if (head === "replace" && args.length === 2) opened = { piece: "replace", section: args[0], id: args[1] };
  if (head === "project" && args.length === 1) opened = { piece: "project", key: args[0] };
  return opened === null ? NOTHING_OPEN : { ...opened, ...options };
}

const enc = (...parts: string[]): string => parts.map(encodePart).join("/");

/** The route of `address`. */
export function routeOf(address: Address): string {
  let opened: string;
  switch (address.piece) {
    case "page": opened = ""; break;
    case "global": opened = "global"; break;
    case "add": opened = address.kind === null || address.name === null
      ? "add" : `add/${enc(address.kind, address.name)}`; break;
    case "item": opened = `item/${enc(address.section, address.kind, address.name)}`; break;
    case "stray": opened = `stray/${enc(address.harness, address.name)}`; break;
    case "kind": opened = `kind/${enc(address.section, address.kind)}`; break;
    case "replace": opened = `replace/${enc(address.section, address.id)}`; break;
    case "project": opened = `project/${enc(address.key)}`; break;
  }
  const prefix = [address.show === undefined ? "" : `show/${enc(address.show)}`,
    address.only === undefined ? "" : `only/${address.only}`].filter(Boolean);
  const suffix = address.as === undefined ? [] : [`as/${enc(address.as)}`];
  return [...prefix, opened, ...suffix].filter(Boolean).join("/");
}

/** Whether two addresses name the same thing. */
export function sameAddress(a: Address, b: Address): boolean {
  return a.piece === b.piece && routeOf(a) === routeOf(b);
}

/** The opened item `kind` `name` of section `section` (`user` or a project section's name). */
export function itemAddress(section: string, kind: string, name: string): Address {
  return { piece: "item", section, kind, name };
}

/** Whether `address` opens the item `kind` `name` of section `section`. */
export function opensItem(address: Address, section: string, kind: string, name: string): boolean {
  return address.piece === "item" && address.section === section && address.kind === kind && address.name === name;
}

/** The kind a folded group of section `section` shows open: the kind `address` opens there,
 * or the kind of the item it opens there, since that item is drawn among its kind's rows. */
export function openKind(address: Address, section: string): string | null {
  if ((address.piece === "kind" || address.piece === "item") && address.section === section) return address.kind;
  return null;
}

/** What `Close` leaves open: an item opened inside its kind closes to the kind, anything
 * else to nothing. */
export function closed(address: Address, folded: boolean): Address {
  const options: AddressOptions = {};
  if (address.show !== undefined) options.show = address.show;
  if (address.only !== undefined) options.only = address.only;
  if (address.piece === "item" && folded) {
    return { piece: "kind", section: address.section, kind: address.kind, ...options };
  }
  return { piece: "page", ...options };
}

/** The path the browser's address bar shows for `address`. */
export function addressPath(address: Address): string {
  return `/m/loadout/${routeOf(address)}`;
}

/** The path to write in the browser's address for `address`, rewriting the entry it is on:
 * null when the address already says it, or the document is not at the page. */
export function pathToWrite(address: Address, pathname: string): string | null {
  if (!/^\/m\/loadout(\/|$)/.test(pathname)) return null;
  const path = addressPath(address);
  return path === pathname ? null : path;
}

/**
 * Whether what `address` names is on the page now: null when it is (or the page has
 * nothing open), else the dim line the page shows at its foot as it opens with nothing
 * open. `unlisted` holds `<kind>/<name>` for each file in the folder no section lists; Add on a file
 * is checked against it, and a filtered view against `projects`.
 */
export function goneLine(address: Address, view: View, problems: readonly Problem[],
                         unlisted: ReadonlySet<string> | null, projects: readonly Project[] | null): string | null {
  const named = (section: string): string => {
    const found = view.sections.find((s) => (s.where === "user" ? "user" : s.name) === section);
    return found === undefined ? section : sectionWord(found, view.home);
  };
  switch (address.piece) {
    case "page":
    case "global":
      return null;
    case "stray":
      return null;
    case "add":
      if (address.kind === null || unlisted === null || unlisted.has(`${address.kind}/${address.name}`)) return null;
      return `${address.name} is no longer a file no section lists.`;
    case "item":
      if (view.items.some((i) => i.scope === address.section && i.kind === address.kind && i.name === address.name)) {
        return null;
      }
      return `${named(address.section)} no longer lists the ${kindWord(address.kind)} ${address.name}.`;
    case "kind":
      if (view.items.some((i) => i.scope === address.section && i.kind === address.kind)) return null;
      return `${named(address.section)} lists no ${kindFolded(address.kind).toLowerCase()} now.`;
    case "replace":
      if (problems.some((p) => p.act?.verb === "replace" && p.act.id === address.id && p.act.section === address.section)) {
        return null;
      }
      if (view.rows.some((r) => r.replaceable && (r.scope ?? "user") === address.section
                                && `${r.kind}:${r.name}@${r.harness}` === address.id)) {
        return null;
      }
      return `Nothing at ${address.id} needs Replace now.`;
    case "project":
      if (projects === null || projectNamed(projects, address.key) !== null) return null;
      return `No project is named ${address.key}.`;
  }
}

/** `goneLine` for what the page judges from the view and the folder read: a filtered
 * view's project is judged with it, so here it is never gone; Add on a file is judged
 * only once the folder is read (`unlisted` not null). */
export function goneLineOf(address: Address, view: View, problems: readonly Problem[] = [],
                           unlisted: ReadonlySet<string> | null = null): string | null {
  return goneLine(address, view, problems, unlisted, null);
}

// -- the filtered view -----------------------------------------------------------------------

/** The project `key` names, matched ignoring case, an exact match first; null for none. */
export function projectNamed(projects: readonly Project[], key: string): Project | null {
  const exact = projects.find((p) => p.key === key);
  if (exact !== undefined) return exact;
  const lower = key.toLowerCase();
  return projects.find((p) => p.key.toLowerCase() === lower) ?? null;
}

/** The project's section at its root: the key section matching its key ignoring case, or
 * the path section whose root is the project's root exactly; null when it has none. Add
 * reads it to offer a project with no section there. `view` is `/api/view`'s or
 * `/api/list`'s: only its sections are read. */
export function sectionFor(project: Project, view: { sections: readonly Section[] }): string | null {
  const lower = project.key.toLowerCase();
  const keyed = view.sections.find((s) => s.where === "key" && s.name.toLowerCase() === lower);
  if (keyed !== undefined) return keyed.name;
  const rooted = view.sections.find((s) => s.where === "path" && s.root === project.root);
  return rooted === undefined ? null : rooted.name;
}

/** Every section of the project, which loadout places into its folder: the key section
 * matching its key ignoring case, then each path section at its root or under it, in the
 * manifest's order. A path section is the project's when projects maps its root to the
 * project's key (`project`), or, as without projects, when its root is the project's root
 * exactly. The filtered view and the Projects page's `Loadout` row both read this join. */
export function sectionsFor(project: Project, view: { sections: readonly Section[] }): string[] {
  const lower = project.key.toLowerCase();
  const names: string[] = [];
  const keyed = view.sections.find((s) => s.where === "key" && s.name.toLowerCase() === lower);
  if (keyed !== undefined) names.push(keyed.name);
  for (const section of view.sections) {
    if (section.where !== "path" || names.includes(section.name)) continue;
    if (section.project === project.key || section.root === project.root) names.push(section.name);
  }
  return names;
}

/** The filter line's fixed words. */
export const PROJECT_LABEL = "Project";
export const ALL_OF_LOADOUT = "All of loadout";
/** The link under the project's own group, to the project on the Projects page. */
export const PROJECT_LINK = "Project";

/** `view` cut to what sessions in a project load: Your items (the global file and the
 * skills modules took over among them) and the project's sections `sections`. Verdict,
 * problems and counts read from it count only those. */
export function narrowed(view: View, sections: readonly string[]): View {
  const keep = (scope: string | null): boolean => scope === "user" || (scope !== null && sections.includes(scope));
  return {
    ...view,
    sections: view.sections.filter((s) => s.where === "user" || sections.includes(s.name)),
    items: view.items.filter((item) => keep(item.scope)),
    rows: view.rows.filter((row) => keep(row.scope)),
  };
}

export interface FilteredView {
  project: Project;
  /** The project's key, set in the filter line's picker. */
  key: string;
  /** `what sessions in <root> load`, the root in `~` form. */
  where: string;
  /** Placed over the project's sections and Your items only. */
  placed: PlacedView;
  /** Each section of the project as `<label>  <n> of its own`, in `sectionsFor`'s order:
   * the one at its root labelled by its key, a path section under its root by its `~`
   * path. Empty when it has none. */
  own: { label: string; count: string; group: GroupView }[];
  /** `Yours too`: Your items, the global file among them. */
  yours: { label: string; count: string; group: GroupView };
  /** The skills modules took over, which the project's sessions load too. */
  modules: GroupView[];
}

/** The filtered view of project `key`, or null when no project has that key. The Folder
 * lines are hidden there. */
export function filteredView(key: string, projects: readonly Project[], view: View): FilteredView | null {
  const project = projectNamed(projects, key);
  if (project === null) return null;
  const sections = sectionsFor(project, view);
  const cut = narrowed(view, sections);
  const items = itemsView(cut);
  const mine = items.groups.find((g) => g.key === "user") as GroupView;
  const atRoot = sectionFor(project, view);
  const own = sections.flatMap((name) => {
    const group = items.groups.find((g) => g.module === null && g.key === name);
    if (group === undefined) return [];
    const section = view.sections.find((s) => s.name === name) as Section;
    const label = name === atRoot ? project.key : sectionWord(section, view.home);
    return [{ label, count: `${group.rows.length} of its own`, group }];
  });
  return {
    project, key: project.key, where: `what sessions in ${homeForm(project.root, view.home)} load`,
    placed: placedView(cut, items), own, yours: { label: "Yours too", count: mine.count, group: mine },
    modules: items.groups.filter((g) => g.module !== null),
  };
}

/** One project in the filter line's picker. */
export interface ProjectChoice {
  key: string;
  /** Its root in `~` form, dim. */
  root: string;
  picked: boolean;
}

/** The filter line's picker: each project, the one shown picked. */
export function projectChoices(projects: readonly Project[], shown: Project, view: View): ProjectChoice[] {
  return projects.map((p) => ({ key: p.key, root: homeForm(p.root, view.home), picked: p.key === shown.key }));
}

/** The words for a filtered view's address while `/api/projects` can't say which projects
 * there are (`cause` busy, unreadable or error): the page shows all of loadout. */
export function unfilteredLine(key: string, cause: string): string {
  return cause === "busy" ? `Projects is busy, so this shows all of loadout, not only what ${key} loads.`
    : `Projects can't be read, so this shows all of loadout, not only what ${key} loads.`;
}
