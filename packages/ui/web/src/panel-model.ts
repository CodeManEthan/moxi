// The side panels' state, with no DOM: what is kept, the first load, and how much of the
// window the two sides take. The shell draws what `layout` returns. A side that nothing
// fills is not there, and the page area is the window less what the sides that are there
// take. Lying over the page takes nothing.

import { iconName } from "./icon.ts";

/** One side. */
export type Side = "left" | "right";

/** How a side is drawn. `none` is not drawn. `over` lies over the page and takes no width. */
export type Pose = "none" | "strip" | "docked" | "over";

/** A filter the right side can stand at. `shows` reads it. */
export type FeedFilter = "needs" | "live" | "all";

/** The browser item that keeps both sides. A blocked store reads as the defaults. */
export const PANELS_STORAGE = "moxi-ui-panels";

/** The closed strip, the same number as `--moxi-strip-width`. */
export const STRIP_PX = 44;

/** Docking starts here. Under it, and above a phone, an opened side lies over the page. */
export const DOCK_FROM = 1024;

/** At this width and under, no side is drawn. */
export const PHONE_PX = 720;

/** A docked arrangement must leave at least this much page area, or the right lies over. */
export const MIN_PAGE = 560;

/** The gutters the room takes off the page area, 32 px at each side. */
export const GUTTER = 64;

/** How far an arrow key moves a panel's inner edge. */
export const NUDGE_PX = 16;

export const LEFT_DEFAULT = 280;
export const LEFT_MIN = 220;
export const LEFT_MAX = 400;
export const RIGHT_DEFAULT = 340;
export const RIGHT_MIN = 280;
export const RIGHT_MAX = 480;

/** One side as the browser keeps it. */
export interface SideKept {
  open: boolean;
  width: number;
}

/** Both sides, under `PANELS_STORAGE`. */
export interface Kept {
  left: SideKept;
  right: SideKept;
}

/** What one side takes in a layout. */
export interface SideFrame {
  pose: Pose;
  /** The panel's width, the strip, or 0 when the side is not drawn. */
  width: number;
  /** Pixels taken from the window. An overlay and a side that is not drawn take 0. */
  takes: number;
}

/** The frame for one window. `room` is the page area less the gutters. */
export interface PageFrame {
  left: SideFrame;
  right: SideFrame;
  pageArea: number;
  room: number;
  /** A dim layer behind an overlay, only under `DOCK_FROM`. Wider, an overlay has none. */
  backdrop: boolean;
}

/** Which sides something fills. */
export interface Fill {
  left: boolean;
  right: boolean;
}

/** Whether each side is open for this window, after the width's rule. */
export interface OpenIntent {
  left: boolean;
  right: boolean;
}

/** What `shows` reads. */
export interface ShowsState {
  /** Home, and not the window form. */
  home: boolean;
  rightPose: Pose;
  optionsOpen: boolean;
  filter: FeedFilter;
  rightFilled: boolean;
}

/** One section a side is showing. The shell draws its heading; the section draws its rows. */
export interface Section {
  side: Side;
  id: string;
  title: string;
  /** One of the icon set's names, or "" when it has none. */
  icon: string;
  order: number;
  /** A count at the strip item. 0 is not shown. */
  count: number;
}

const NONE: SideFrame = { pose: "none", width: 0, takes: 0 };

/** The defaults: the left side open, the right closed, each at its own width. */
export function defaultKept(): Kept {
  return {
    left: { open: true, width: LEFT_DEFAULT },
    right: { open: false, width: RIGHT_DEFAULT },
  };
}

/** The width `side` allows, or its default when `width` is not a finite number. */
export function clampWidth(side: Side, width: number): number {
  const min = side === "left" ? LEFT_MIN : RIGHT_MIN;
  const max = side === "left" ? LEFT_MAX : RIGHT_MAX;
  const base = side === "left" ? LEFT_DEFAULT : RIGHT_DEFAULT;
  if (!Number.isFinite(width)) return base;
  return Math.min(max, Math.max(min, width));
}

/** `width` moved by `delta` px, kept inside the side's range. */
export function nudge(side: Side, width: number, delta: number): number {
  return clampWidth(side, width + delta);
}

function oneSide(value: unknown, fallback: SideKept, side: Side): SideKept {
  if (typeof value !== "object" || value === null) return { ...fallback };
  const record = value as Record<string, unknown>;
  return {
    open: typeof record.open === "boolean" ? record.open : fallback.open,
    width: typeof record.width === "number" ? clampWidth(side, record.width) : fallback.width,
  };
}

/**
 * `raw` from `PANELS_STORAGE`. Anything that is not that item, or a side it does not
 * carry, reads as that side's default. A width outside the range is brought inside it.
 */
export function readKept(raw: string | null): Kept {
  const base = defaultKept();
  if (raw === null || raw === "") return base;
  try {
    const parsed = JSON.parse(raw) as unknown;
    if (typeof parsed !== "object" || parsed === null) return base;
    const record = parsed as Record<string, unknown>;
    return {
      left: oneSide(record.left, base.left, "left"),
      right: oneSide(record.right, base.right, "right"),
    };
  } catch {
    return base;
  }
}

/** The item `readKept` reads back. */
export function writeKept(kept: Kept): string {
  return JSON.stringify({
    left: { open: kept.left.open, width: kept.left.width },
    right: { open: kept.right.open, width: kept.right.width },
  });
}

/**
 * Whether each side is open at `windowPx`.
 *
 * At a phone's width both are closed. From there up to `DOCK_FROM` the saved open state
 * is not applied: a side opens only when `session` says so for this visit. At `DOCK_FROM`
 * and wider, `session` wins when it has a choice and the saved state otherwise. With
 * nothing saved, that is the left open and the right closed.
 */
export function intent(
  windowPx: number,
  kept: Kept,
  session: { left: boolean | null; right: boolean | null },
): OpenIntent {
  if (!Number.isFinite(windowPx) || windowPx <= PHONE_PX) return { left: false, right: false };
  if (windowPx < DOCK_FROM) {
    return { left: session.left === true, right: session.right === true };
  }
  return {
    left: session.left ?? kept.left.open,
    right: session.right ?? kept.right.open,
  };
}

/** The kind of window `windowPx` is: `phone` draws no side, `narrow` lies an opened side
 * over the page, `wide` docks it. What a visit opened in one kind doesn't hold in another. */
export function windowKind(windowPx: number): "phone" | "narrow" | "wide" {
  if (!Number.isFinite(windowPx) || windowPx <= PHONE_PX) return "phone";
  return windowPx < DOCK_FROM ? "narrow" : "wide";
}

function place(filled: boolean, isOpen: boolean, panel: number, narrow: boolean): SideFrame {
  if (!filled) return { ...NONE };
  if (!isOpen) return { pose: "strip", width: STRIP_PX, takes: STRIP_PX };
  if (narrow) return { pose: "over", width: panel, takes: 0 };
  return { pose: "docked", width: panel, takes: panel };
}

/**
 * The frame for a window `windowPx` wide. A side `fill` leaves out is not drawn. At
 * `PHONE_PX` and under nothing is drawn. Under `DOCK_FROM` an open side lies over the
 * page. At `DOCK_FROM` and wider a side docks while the page area stays at least
 * `MIN_PAGE`; when docking both would leave less, the right lies over, and a left that
 * still leaves less lies over too.
 */
export function layout(windowPx: number, kept: Kept, open: OpenIntent, fill: Fill): PageFrame {
  const width = Number.isFinite(windowPx) && windowPx > 0 ? windowPx : 0;
  const bare = (): PageFrame => ({
    left: { ...NONE }, right: { ...NONE }, pageArea: width, room: width - GUTTER, backdrop: false,
  });
  if (width <= PHONE_PX || (!fill.left && !fill.right)) return bare();
  const narrow = width < DOCK_FROM;
  let left = place(fill.left, open.left, clampWidth("left", kept.left.width), narrow);
  let right = place(fill.right, open.right, clampWidth("right", kept.right.width), narrow);
  if (!narrow && width - left.takes - right.takes < MIN_PAGE) {
    if (right.pose === "docked") right = { pose: "over", width: right.width, takes: 0 };
    if (left.pose === "docked" && width - left.takes - right.takes < MIN_PAGE) {
      left = { pose: "over", width: left.width, takes: 0 };
    }
  }
  const pageArea = width - left.takes - right.takes;
  const backdrop = narrow && (left.pose === "over" || right.pose === "over");
  return { left, right, pageArea, room: pageArea - GUTTER, backdrop };
}

/** Whether the right side can open at a section: it is there, the window is wide enough,
 * and the launch box's options panel is not covering it. */
export function canOpen(state: {
  home: boolean;
  rightFilled: boolean;
  windowPx: number;
  optionsOpen: boolean;
}): boolean {
  return state.home && state.rightFilled && state.windowPx > PHONE_PX && !state.optionsOpen;
}

/**
 * Whether the feed standing at `filter` has `section` drawn. `needs` only at its own
 * filter. `live` at `live` or at `all`. `all` only at `all`.
 */
export function sectionShown(filter: FeedFilter, section: FeedFilter): boolean {
  if (section === "needs") return filter === "needs";
  if (section === "live") return filter === "live" || filter === "all";
  return filter === "all";
}

/**
 * True only while the right side is open and docked on Home, options is not over it, and
 * the feed has `section` drawn.
 */
export function showsOf(state: ShowsState, section: FeedFilter): boolean {
  if (!state.home || !state.rightFilled || state.optionsOpen || state.rightPose !== "docked") return false;
  return sectionShown(state.filter, section);
}

const FILTERS: readonly FeedFilter[] = ["needs", "live", "all"];

/** Whether `name` is a section `shows` and `open` take. */
export function isFilter(name: string): name is FeedFilter {
  return (FILTERS as readonly string[]).includes(name);
}

/**
 * Sections from a `moxi-panel-sections` detail, `{sections}`. Null when `detail` has no
 * `sections` list. A bad item is left out. Order is `order`, then `id`. The same `id`
 * twice keeps the first.
 */
export function readSections(detail: unknown): { sections: Section[] } | null {
  if (typeof detail !== "object" || detail === null) return null;
  const record = detail as Record<string, unknown>;
  if (!Array.isArray(record.sections)) return null;
  const sections: Section[] = [];
  const seen = new Set<string>();
  for (const item of record.sections) {
    if (typeof item !== "object" || item === null) continue;
    const row = item as Record<string, unknown>;
    if (row.side !== "left" && row.side !== "right") continue;
    if (typeof row.id !== "string" || row.id === "" || seen.has(row.id)) continue;
    if (typeof row.title !== "string" || row.title === "") continue;
    seen.add(row.id);
    const order = typeof row.order === "number" && Number.isFinite(row.order) ? row.order : 500;
    const count = typeof row.count === "number" && Number.isFinite(row.count) && row.count > 0
      ? Math.floor(row.count) : 0;
    sections.push({
      side: row.side, id: row.id, title: row.title,
      icon: iconName(row.icon),
      order, count,
    });
  }
  sections.sort((a, b) => a.order - b.order || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
  return { sections };
}

/** The words of a strip item's count: `999+` above 999, where the figure would cover the glyph. */
export function stripCount(count: number): string {
  return count > 999 ? "999+" : String(count);
}

/**
 * The strip item the arrow keys move to, from `current` among `count` items. Null for a
 * key that is not an arrow, and when the strip has nothing.
 */
export function stripIndex(current: number, count: number, key: string): number | null {
  if (count <= 0) return null;
  if (key === "ArrowDown" || key === "ArrowRight") return (current + 1) % count;
  if (key === "ArrowUp" || key === "ArrowLeft") return (current - 1 + count) % count;
  return null;
}

/** What a panel key asks: one side, both, or the focused row's pin. */
export type PanelKey = Side | "both" | "pin";

/** The typed characters the panel keys answer to. */
const PANEL_KEYS: ReadonlyMap<string, PanelKey> = new Map<string, PanelKey>([
  ["P", "pin"],
  ["[", "left"],
  ["\\", "both"],
  ["]", "right"],
  ["p", "pin"],
]);

/** A key press as the panel keys read it; a `KeyboardEvent` is one. */
export interface PanelPress {
  /** The typed character. */
  key: string;
  ctrlKey: boolean;
  metaKey: boolean;
  /** Whether the key is held down and this press repeats it. */
  repeat: boolean;
  getModifierState(name: string): boolean;
}

/**
 * The panel key `pressed` is, or null. It matches the typed character, so a layout that
 * types `[` with AltGr or with Option gives `[`. Null while the keys are off (`on`
 * false) or a field is typed in, for the repeats of a held key, with Meta held, and with
 * Ctrl held unless AltGraph is on, since Windows reports AltGr as Ctrl and Alt. Alt and
 * Shift are not read: macOS reports Option as Alt, and Shift types `P`.
 */
export function panelKey(pressed: PanelPress, { on, typing }: { on: boolean; typing: boolean }): PanelKey | null {
  if (!on || typing || pressed.repeat || pressed.metaKey) return null;
  if (pressed.ctrlKey && !pressed.getModifierState("AltGraph")) return null;
  return PANEL_KEYS.get(pressed.key) ?? null;
}

/** The input types a person types text into. */
const TEXT_INPUTS = new Set(["date", "datetime-local", "email", "month", "number", "password", "search", "tel",
                             "text", "time", "url", "week"]);

/** An element as `isTextField` reads it; an `Element` is one. */
export interface FieldLike {
  localName: string;
  /** An input's type. */
  type?: string;
  isContentEditable?: boolean;
}

/** Whether `node` is a field typed in: a text area, a list box, a text input, or editable text. */
export function isTextField(node: FieldLike | null): boolean {
  if (node === null) return false;
  if (node.localName === "textarea" || node.localName === "select") return true;
  if (node.localName === "input") return TEXT_INPUTS.has(node.type ?? "text");
  return node.isContentEditable === true;
}

/** Whether the root's `data-panel-keys` turns the keys on: anything but `off`, so a
 * document from before the setting keeps them. */
export function keysOn(value: string | null | undefined): boolean {
  return value !== "off";
}

/** A toggle's tooltip: the panel's name, with its key while the keys are on. */
export function toggleTip(side: Side, on: boolean): string {
  const name = side === "left" ? "Pinned panel" : "Needs you panel";
  return on ? `${name}  ${side === "left" ? "[" : "]"}` : name;
}

/**
 * What `\` does with the sides that are there and the ones open now: closes the open ones
 * and gives them back as `kept`, or, with none open, opens those `kept` names that are
 * there, or every one there when it names none.
 */
export function bothKey(there: readonly Side[], open: readonly Side[], kept: readonly Side[]):
  { open: Side[]; kept: Side[] } {
  const shown = there.filter((side) => open.includes(side));
  if (shown.length > 0) return { open: [], kept: shown };
  const back = there.filter((side) => kept.includes(side));
  return { open: back.length > 0 ? back : [...there], kept: [] };
}
