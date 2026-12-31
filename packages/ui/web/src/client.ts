// /m/ui/client.js: the component contract's one shared script.
//
// Every component imports it by that absolute URL, which every build leaves external, so
// one copy runs in the shell's one document and every module's components share it. It
// holds no Lit. Within contract 1 its exports only grow: a new export, a new theme token
// or a new optional declaration field. Removing or renaming one is contract 2.
//
// A component reaches data only through `api` and `subscribe`, for its own module, and
// links to another module only through `navigate` or `place`, and only while
// `installed` says that module is there. It runs a confirmed act only through `confirm`.
// A page writes its own address only through `setAddress`, and while it has changes not
// saved it takes `holdLeave`, so nothing moves off it without its say.
// On the phone, through the gateway, `gateway` is true, and a component hides what the
// phone can't reach.
//
// It marks the page root (the shell's `#moxi-panel`, else the document's root element)
// with `data-reading="<n>"` while n reads that decide the page's layout are out, and takes
// the mark away at none: each `api` read (not a post) until its answer has been drawn,
// each `subscribe` until its first value (at most `FIRST_VALUE_MS`), each `place` until
// its element is placed, and each read a page defers through `readLater` from when it is
// scheduled until its answer has been drawn. A test presses only once the mark is gone, so
// no late answer moves a control under its press.
//
// Every time a page shows a person goes through `times` (`times.ts`), in the zone and
// clock of the core's time settings, which the shell writes on its document's root.
//
// It also defines `<moxi-ui-form>`, the one form renderer, `<moxi-ui-confirm>`, the
// one dialog, which `confirm` and `confirmRun` show, `<moxi-ui-row>`, the two-line row of
// a list, `<moxi-ui-rail>` with its `<moxi-ui-mark>` cells, a line of step markers,
// `<moxi-ui-tabs>` with its `<moxi-ui-tab>` children, a strip of tabs, `<moxi-ui-meter>`,
// a small bar with one or more ticks, `<moxi-ui-spark>`, a sparkline, `<moxi-ui-popover>`,
// a box that hangs beside a control, `<moxi-ui-switch>` with its `<moxi-ui-segment>`
// children, a segmented switch, `<moxi-ui-toggle>`, an on/off switch, `<moxi-ui-frame>`, a list with a pane beside it,
// `<moxi-ui-harness>`, the mark of the harness a session runs on, `<moxi-ui-icon>`, one
// small line glyph, `<moxi-ui-empty>`, what an empty section draws, `<moxi-ui-notice>`,
// a failure or waiting notice, and `<moxi-ui-markdown>`, the safe Markdown reader, so every
// page can use them. `kitStyles` draws the kit's page header, sections, tables, chips,
// buttons, tiles and links, for a page to add to its own shadow root.
//
// It also defines `<moxi-ui-pin>`, the control a page puts in a row to pin the thing the
// row shows, and holds the shell's pins for the tab: `pins`, `pin` and `unpin`, which share
// one subscription to the topic `ui.pins` while any caller listens.

import { defineConfirm } from "./confirm.ts";
import { DESK_RUN, isConfirmed, isSheetLines, MAY_HAVE_ACTED, mintKey, outcomeOf, pagePath, SIGNED_OUT } from "./confirm-model.ts";
import { defineForm } from "./form.ts";
import { defineFrame } from "./frame.ts";
import { startKeys } from "./keys.ts";
import { defineMarkdown } from "./markdown.ts";
import { showToast } from "./toast.ts";
import { isActionLabel } from "./toast-model.ts";
import { bandText, endingReach, gatewayConfirm, gatewayInfo, reachOf } from "./gateway-model.ts";
import type { Reach } from "./gateway-model.ts";
import { endsSession, fetchOpener, refusalMarked, TabPush } from "./push.ts";
import type { Opener } from "./push.ts";
import { Gate } from "./hold-model.ts";
import { waitedMs } from "./wait-model.ts";
import { ReadingCount } from "./reading-model.ts";
import { defineRow } from "./row.ts";
import { defineRail } from "./rail.ts";
import { defineTabs } from "./tabs.ts";
import { defineMeter } from "./meter.ts";
import { defineHarness } from "./harness.ts";
import { defineIcon, ICON_NAMES as ICONS } from "./icon.ts";
import { defineEmpty } from "./empty.ts";
import { defineNotice } from "./notice.ts";
import { definePin, pinLabel, pinsOf, refusalText } from "./pin.ts";
import { kitSheet } from "./kit.ts";
import { defineSpark } from "./spark.ts";
import { definePopover } from "./popover.ts";
import { defineSwitch } from "./switch.ts";
import { defineToggle } from "./toggle.ts";
import { apiTarget, checkAttributes, checkName, panelTarget, scriptUrl } from "./rules.ts";
import { boot, phoneNameOf, where } from "./shell.ts";
import { panels as sidePanels } from "./panels.ts";
import { reviewOf } from "./review-model.ts";
import { panelBlocks, pinKinds } from "./views.ts";
import { hold, holds } from "./takeover.ts";
import { duration as durationOf, times as timesOf, timesFor as timesForOf } from "./times.ts";
import { POP_OUT_HEIGHT_PX, POP_OUT_WIDTH_PX, readBackInto, windowName, windowPath } from "./window-model.ts";

/** The component contract version this script speaks. */
export const CONTRACT: number = 1;

/** What the right side can be asked for: `needs`, `live` or `all`. */
export type PanelSection = "needs" | "live" | "all";

/** Home's right side, as a page asks it. */
export interface Panels {
  /** True only while the right side is docked open on Home and has `section` drawn. */
  shows(section: PanelSection): boolean;
  /** Opens the right side at `section` and moves the focus there. False, and nothing done,
   * where the side can't show it. */
  open(section: PanelSection): boolean;
}

export const panels: Panels = sidePanels;

/** One attribute a component declares; a host passes it as an HTML attribute. */
export interface AttributeInfo {
  name: string;
  type: "string" | "int" | "bool" | "enum";
  /** An enum's words; empty for the other types. */
  values: string[];
  required: boolean;
  doc: string;
}

/** One component a module declares, as the shell checked it. */
export interface ComponentInfo {
  name: string;
  /** The custom element's name, `moxi-<module>-<name>`. */
  element: string;
  /** The asset that defines the element. */
  script: string;
  /** The script's URL, `/m/<module>/<script>`. */
  url: string;
  title: string;
  doc: string;
  contract: number;
  place: "page" | "block" | "inline";
  /** Whether the shell's own views may place it. */
  home: boolean;
  /** Where Home places a `home` block: its one main spot, a row under it, a hidden place
   * for a component that reports facts about things another row draws, or one of the
   * desk's sections. Null for a block placed on the Modules page and for a component that
   * is no home block. */
  home_as: "main" | "row" | "facts" | "agents" | "projects" | "tools" | "log" | null;
  /** On a `facts` component, the kinds of thing its facts are about; on a `row` or section
   * component, the kinds of thing it draws and takes facts about: a session (by claim)
   * or a harness (by name). Null on any other component, and on one that takes no facts. */
  about: Array<"session" | "harness"> | null;
  /** The side panel on Home a block takes a place in; null on any other component. */
  panel: "left" | "right" | null;
  /** On a panel block, the glyph its section's heading and strip item show; on a block
   * with `pin_kind`, the glyph of its kind; null for none. */
  icon: string | null;
  /** The kind of pin a block draws a pin's row of: with its attribute `key` set it draws
   * the row of that one pin, and with `find` set and no `key` it is asked what can be
   * pinned that fits the text in `find`. Null on any other component. */
  pin_kind: string | null;
  /** A page's group in the band of pages; null on a component that is no page. */
  group: "daily" | "setup" | null;
  /** From 0 to 999, lower first: a page's place in its group, a main piece's rank, a
   * row's place among rows or a panel block's place in its side. Null on any other
   * component. */
  order: number | null;
  /** The modules whose presence takes a page's entry out of the band; its address still
   * opens it. Null on a component that is no page. */
  band_unless: string[] | null;
  attributes: AttributeInfo[];
}

/** An answer from `api`. `status` is 0 when no answer came (a network failure). `data`
 * is the parsed JSON body, or null when the body is empty or not JSON. */
export interface ApiResult {
  status: number;
  data: any;
}

/**
 * What `confirm` resolves with. `accepted` carries the status path the module gave,
 * relative to its own page (`/api/status?job=...`); `refused` the answer's status and a
 * line of text; `unknown` a line of text. `cancelled` means the sheet was closed and
 * nothing was sent. `desk` means the phone can't run the act here, so the sheet pointed at
 * the desk and nothing reached the module; `text` is what it said.
 */
export type ConfirmOutcome =
  | { outcome: "accepted"; status: string }
  | { outcome: "refused"; code: number; text: string }
  | { outcome: "unknown"; text: string }
  | { outcome: "cancelled" }
  | { outcome: "desk"; text: string };

/** How a sheet's line is marked: a line a change adds, a line it removes, or a line it
 * leaves as it is, shown among them. */
export type LineMark = "added" | "removed" | "same";

/** One line of a confirm sheet: a paragraph, or a marked line of a change. */
export type SheetLine = string | { text: string; mark: LineMark };

/** The theme modes: `system` follows the browser's colour scheme. */
export type ThemeMode = "system" | "light" | "dark";

/** A moment as stores hold it: epoch seconds, or ISO 8601 text with a zone
 * (`2026-11-08T14:03:09Z`). Anything else a form is given comes back as given. */
export type TimeAt = number | string;

/** A zone (an IANA name) and a clock (`12-hour` or `24-hour`) to show times in. One that
 * is missing, or that the browser can't use, is the browser's own. */
export interface TimeSettings {
  zone?: string | null;
  clock?: string | null;
}

/** Two moments a `duration` runs between, each as `TimeAt` takes it. */
export interface TimeSpan {
  start?: TimeAt;
  end?: TimeAt;
}

/**
 * The forms every time a page shows goes through, the same as the core's `moxi.times`:
 * built from one set of fields in the zone, with English month and weekday names and ISO
 * dates in both clocks. "Today", "the next six days" and "this year" are judged in the
 * zone, with `now` (default the time now) as today.
 *
 * - `clock`: `19:12` or `7:12 PM`.
 * - `near`: `19:12` today (`today 19:12` with `sayToday`); `Fri Nov 13 09:00` in the next
 *   six days; `Nov 4 19:12` another day this year; `2025-11-04 19:12` another year. With
 *   `words`, `yesterday 21:34`, `tomorrow 00:10`, and `Wed 23:58` for another day within
 *   six days either side.
 * - `moment`: `2026-11-08 19:12`.
 * - `day`: `2026-11-08`.
 * - `date`: a moment or a `YYYY-MM-DD` day as `Nov 5` this year, `2025-11-05` another; with
 *   `words`, `today`, `yesterday`, `tomorrow` or `Wed` within six days either side.
 * - `timeOfDay`: a schedule's `17:30` in the clock, `5:30 PM`; other text as given.
 * - `parseTimeOfDay`: `5:30 PM` or `17:30` as `17:30`; throws `RangeError` otherwise.
 *
 * A caller that starts a sentence or a heading with a day word capitalises it itself.
 */
export interface Times {
  clock(at: TimeAt, options?: { showSeconds?: boolean }): string;
  near(at: TimeAt, options?: { now?: TimeAt; showSeconds?: boolean; sayToday?: boolean; words?: boolean }): string;
  moment(at: TimeAt, options?: { showSeconds?: boolean }): string;
  day(at: TimeAt): string;
  date(at: TimeAt, options?: { now?: TimeAt; words?: boolean }): string;
  timeOfDay(text: string): string;
  parseTimeOfDay(text: string): string;
}

/** One entry of a switch table, as `moxi config show --json` lists it. */
export interface FieldEntry {
  /** The entry's own name. */
  name: string;
  /** What a write names: `<table key>.<entry>`. */
  key: string;
  value: boolean;
  /** `default` while no file names the entry, else `file` or `env`. */
  source: string;
  /** The units and wraps that name the entry as their switch. */
  named_by?: string[];
  /** When a change applies. */
  mark?: string;
  /** The shell refuses a write to the entry for this run: it is shown off. */
  locked?: boolean;
}

/**
 * One field of `<moxi-ui-form>`, in `moxi.config.Key`'s shape: the settings view gives it
 * with its value, source and mark; a launcher's catalog row adds its own fields. Every
 * field past `name` and `type` is optional. Values are spelled as the command line
 * spells them: `true`/`false`, a number, the plain string, or one TOML value for a table.
 */
export interface FieldDescriptor {
  name: string;
  /** `bool`, `int`, `float`, `string`, `path`, `enum`, `list` or `table`. */
  type: string;
  default?: string | null;
  /** Help text. */
  doc?: string;
  /** An enum's words. */
  values?: string[] | null;
  read?: string;
  env?: string | null;
  needs?: string | null;
  /** A list's item type. */
  items?: string | null;
  /** The current value. A list may give its items here, and a switch with an optional
   * value gives `true` for on with no value. */
  value?: string | string[] | boolean | null;
  /** A list's current items. */
  value_items?: string[] | null;
  /** `default`, `file` or `env`. */
  source?: string;
  /** When a change applies, as a line to show. */
  mark?: string;
  /** A line to show under the field. */
  note?: string | null;
  /** The field's `needs` module is absent: it is shown off, with `note` saying why. */
  needs_absent?: boolean;
  /** Drawn as one toggle per entry of `entries`. */
  switch_table?: boolean;
  entries?: FieldEntry[] | null;
  /** `"unavailable"` when the entries named only by the module's units could not be
   * listed; `reason` then says why. */
  declarations?: string | null;
  reason?: string | null;
  /** The shell refuses a write to the key for this run: it is shown off, still readable. */
  locked?: boolean;
  /** A catalog row: may be given more than once (a list control). */
  repeatable?: boolean;
  /** A catalog row: a switch plus an optional value. */
  optional_value?: boolean;
  /** A catalog row: shown under "more". */
  hidden?: boolean;
  /** A catalog row: shown off unless this module is installed. */
  requires?: string | null;
  /** A catalog row the launcher owns: not offered. */
  owned?: boolean;
  /** A catalog row of the permission posture: marked so. */
  posture?: boolean;
  flag?: string | null;
  since?: string | null;
}

/**
 * The detail of `moxi-change`, which `<moxi-ui-form mode="each">` sends for each change:
 * exactly one of `value` (a new value, or a switch-table entry's `true`/`false` under its
 * `<table key>.<entry>` name), `add` or `remove` (a list item), or `reset` (back to the
 * default).
 */
export interface FormChange {
  name: string;
  value?: string;
  add?: string;
  remove?: string;
  reset?: true;
}

/** A value of `moxi-submit`: a field's text (null when empty or a switch is off), or a
 * list's items. */
export type FormValue = string | string[] | null;

/** The detail of `moxi-submit`, which `<moxi-ui-form mode="submit">` sends once with
 * every field that is not off. A switch table gives each entry under its
 * `<table key>.<entry>` name. */
export interface FormSubmit {
  values: Record<string, FormValue>;
}

/**
 * `<moxi-ui-form>`, the one form renderer, defined by this script. Set `fields`; choose
 * `mode` (`each`, the default, or `submit`) by attribute or property. The host makes each
 * write and shows the server's answer with `setError` or `setMessage`; a message stays
 * until the user next changes that field.
 */
export interface FormElement extends HTMLElement {
  fields: FieldDescriptor[];
  mode: "each" | "submit";
  /** Every control off, as for a settings file that won't parse. */
  disabled: boolean;
  /** The submit button's text in `submit` mode. */
  submitLabel: string;
  /** Shows `text` as the error of field (or switch-table entry) `name`. */
  setError(name: string, text: string): void;
  /** Shows `lines` under field (or entry) `name`; a warning or error is marked so. */
  setMessage(name: string, lines: string[], kind?: "info" | "warn" | "error"): void;
  /** The values `moxi-submit` would send now. */
  values(): Record<string, FormValue>;
}

/**
 * `<moxi-ui-row>`, the two-line row of a list, defined by this script. It draws what its
 * attributes carry and nothing for one that is unset:
 *
 * - line one: `name`; `where`, dim, after it; `fact` at the right end, dim, in the text
 *   colour with `fact-strong`, or in the text colour at weight 600 with `fact-heavy`
 *   (which wins over `fact-strong`). When the line is too narrow the name and
 *   where are cut before the fact is.
 * - line two, a middle dot between each two phrases: `lead` (dim, or weight 600 with
 *   `lead-heavy`); `lead-more`; `time` and `rest` as one phrase, with `You:` before the
 *   rest when `said-by` is `you`, the rest dim or in the text colour with `rest-strong`;
 *   `tail`. The slot `acts` is the line's right end.
 * - line three: `note`.
 * - `open`: the default slot's content shows under the lines.
 * - `toggles`: the lines show a pointer, and a click on them outside `acts` sends
 *   `moxi-row-toggle`, which bubbles and carries no detail. Line one is the tab stop, a
 *   button whose `aria-expanded` follows `open`; Enter or Space on it sends the event
 *   too. The row does not open itself: the page sets `open`.
 *
 * With `layout="table"` it is a row of a table instead, and reads only `name`, `note`,
 * `toggles` and `open`:
 *
 * - its cells are the page's children with `slot="cell"` and `role="cell"`, one per
 *   column, in order, on the grid of `--moxi-row-columns` (each column a fixed length or
 *   `minmax(0, <n>fr)`), which the page sets on its table; the row adds a 36 px column.
 * - with `toggles`, that column holds the chevron, a button and the row's one control,
 *   named `Open <name>` or `Close <name>`, its `aria-expanded` following `open`. It and a
 *   click on the line send `moxi-row-toggle`; a click that starts on a link, button or
 *   field in a cell, or ends a selection, sends nothing.
 * - its line is a `role="row"`; `note`, the problem line under it, and the default slot's
 *   content while `open`, are each a row of one cell across the columns.
 * - at 720 px and under the line stacks into a card, a cell a line, the chevron at the
 *   right of the first.
 */
export interface RowElement extends HTMLElement {}

/**
 * `<moxi-ui-rail>`, a line of step markers with the line through what is done, defined by
 * this script. Each `<moxi-ui-mark>` child is one cell, in order. It draws what its marks
 * carry and reads nothing:
 *
 * - a mark's `state` is one of `done`, `none`, `yours`, `failed`, `owed`, `waiting`,
 *   `todo` and `child`, and the row states `running`, `scheduled`, `idle`, `held` and
 *   `off`, each its own shape; unset, the cell draws no marker and the line passes
 *   through. `word` is written under the marker, `count` at its corner, and
 *   `label` is its accessible name and hover title, used as given (else the state in
 *   words). `key` is opaque and comes back in the event.
 * - a mark's flags: `settled`, `here` (`▼` over the marker), `open` (a ring and
 *   `aria-expanded`, while the page shows what the marker opened), `quiet` (drawn, not a
 *   button), `wide` (the label's width, showing the mark's own children over the line),
 *   `moving` (a pulsing ring round the marker, held still under reduced motion) and
 *   `stalled` (a still dashed ring and a pause sign). Either ends the name with its word.
 * - the line is solid, in `--moxi-state-done`, from the first marker through each settled
 *   one up to and including the first not settled, and dashed after it.
 * - cells are `--moxi-rail-cell` (56px) wide, a wide one `--moxi-rail-label` (132px).
 * - a click, Enter or Space on a marker sends `moxi-rail-mark` from the rail, bubbling and
 *   crossing shadow roots, with `{key}`. The rail opens nothing itself.
 * - `size="small"`: 11 px markers, no words or counts, no buttons. `vertical`: one mark a
 *   row, its label and word beside it, the line running down.
 */
export interface RailElement extends HTMLElement {}

/** `<moxi-ui-mark>`, one cell of `<moxi-ui-rail>`; its attributes are listed there. Its
 * `focus()` focuses its marker. With the flag `plain` it stands alone, in a row's state
 * cell before the state word: its state's shape, inline in an 11 px box, no button, line,
 * word or count, hidden from assistive tech. */
export interface MarkElement extends HTMLElement {}

/** The detail of `moxi-rail-mark`: the pressed mark's `key`, null when it has none. */
export interface RailMark {
  key: string | null;
}

/**
 * `<moxi-ui-frame>`, a list and the pane that reads one thing beside it, defined by this
 * script. The default slot holds the list; the `pane` slot holds what the pane reads.
 *
 * - At rest the list takes the frame's full width and the pane is not drawn.
 * - `show(from)` opens the pane from any control, a list's selection or a button alike:
 *   the list narrows to one column (432 px) and the pane takes the rest, at the right,
 *   holding to the window's top while the page scrolls and scrolling on its own. The host
 *   carries `open` while the pane is open, so the page can lay its list out for the column.
 * - `pane-width-px` sets the pane's width instead (`540` draws a 540 px sheet beside the
 *   list), and the list takes the rest; in a frame narrower than twice that width the
 *   list and the pane share it evenly.
 * - At 720 px and under, the open pane takes the list's place at the full width, under
 *   the shell's top line and the lines below it, which stay in view, with a back link
 *   first: `‹ ` and the `back` attribute's words (`Back` when unset). The list leaves the
 *   tab order until the pane closes, and its scroll comes back then.
 * - `requestClose()` is the close signal, for the back link, Escape and a page's own
 *   Close: it sends `moxi-pane-close` (bubbling, crossing shadow roots, cancelable, no
 *   detail), and the pane closes unless the page calls `preventDefault`. `hide()` closes
 *   it without asking. On closing, the focus goes back to the control that opened it.
 * - `label` names the pane for a screen reader.
 */
export interface FrameElement extends HTMLElement {
  /** Opens the pane, from `from`, the control that opened it, which gets the focus back
   * when it closes. Opening an open pane changes nothing but that control. */
  show(from?: Element | null): void;
  /** Asks to close the pane: sends `moxi-pane-close`, and closes unless it is prevented.
   * Gives whether the pane closed. */
  requestClose(): boolean;
  /** Closes the pane without asking. */
  hide(): void;
}

/** One entry of a document's contents: a heading's id, level and words. */
export interface Heading {
  id: string;
  level: number;
  text: string;
}

/**
 * `<moxi-ui-markdown>`, the safe Markdown reader, defined by this script. Set `text` to
 * the Markdown to read; it is drawn with DOM calls and text nodes only, in its own shadow
 * root.
 *
 * - It reads a front matter block (left out), headings, paragraphs, fenced code, lists,
 *   block quotes, pipe tables and rules; inline code, strong, emphasis, links and
 *   backslash escapes. Raw HTML stays text: a document can show it, never run it.
 * - A link opens only a web or mail address, in a new tab; any other target is drawn as
 *   its words alone. An image is drawn as its alt text, so a document fetches nothing.
 * - Each heading carries an id from its words, unique within the document.
 * - With the `show-contents` attribute, a margin at the right lists the headings of
 *   levels 1 to 3, each a button that brings its heading into view, above what the page
 *   puts in the `margin` slot. At 720 px and under the margin moves above the document
 *   and the list is not drawn.
 */
export interface MarkdownElement extends HTMLElement {
  text: string;
  /** The document's headings of levels 1 to 3, as the contents list them. */
  readonly contents: readonly Heading[];
}

/**
 * `<moxi-ui-tabs>`, a strip of tabs, defined by this script. Each `<moxi-ui-tab>` child is
 * one tab, in order, its own children its label. It draws what its tabs carry and decides
 * nothing:
 *
 * - a tab's `key` is opaque and comes back in the events; `label`, when set, is its
 *   accessible name in place of its text. Its flags: `selected` (the page's shown tab,
 *   drawn with the accent's underline) and `closable` (a close button after the label;
 *   a closable tab shrinks to `--moxi-tab-min` (96px) before the strip scrolls, and is at
 *   most `--moxi-tab-max` (220px) wide, its label cut with an ellipsis). A gap is drawn
 *   before the first closable tab that follows one that isn't.
 * - the strip's `label` is the tab list's accessible name. Its `action` slot sits just
 *   after the tabs and its `end` slot at the right end; neither scrolls.
 * - a click on a tab, or Enter or Space on it, sends `moxi-tab-select`; a click on its close
 *   button, or Delete on a closable tab, sends `moxi-tab-close`. Both bubble and cross
 *   shadow roots, with `{key}`. The page sets `selected`, and removes a closed tab.
 * - the strip is one tab stop, the selected tab or else the first. The arrow keys move the
 *   focus, wrapping at the ends, and Home and End go to the first and the last; moving
 *   selects nothing. Once a tab closed with the focus in it is gone, the focus goes to the
 *   tab in its place, else the new last one.
 * - the tabs scroll sideways when they don't fit, the edge with tabs out of sight fades, a
 *   wheel over them scrolls them, and the strip scrolls to show the selected tab and the
 *   tab the focus moves to. It is
 *   `--moxi-tabs-height` (40px) tall.
 */
export interface TabsElement extends HTMLElement {}

/** `<moxi-ui-tab>`, one tab of `<moxi-ui-tabs>`; its attributes are listed there. Its
 * `focus()` focuses the tab. */
export interface TabElement extends HTMLElement {}

/** The detail of `moxi-tab-select` and `moxi-tab-close`: the tab's `key`, null when it has none. */
export interface TabEvent {
  key: string | null;
}

/**
 * `<moxi-ui-meter>`, a small bar with its used part, one or more ticks and a label beside
 * it, defined by this script. It draws what its attributes carry:
 *
 * - `value` of `max` (100 when unset) is the used part, held to the bar; unset, the bar is
 *   empty. `tick` is one or more numbers, separated by commas or spaces, each a mark
 *   across the bar on the same scale, such as how much of a window's time has passed, in
 *   `--moxi-text` edged in `--moxi-bg`; unset, none is drawn.
 * - `tone`: `warn`, `error` or `faint` draws the used part in `--moxi-warn`,
 *   `--moxi-error` or `--moxi-text-faint`; unset, it is `--moxi-text-dim`.
 * - its own children are the label, drawn after the bar, dim and small, cut with an
 *   ellipsis. The bar is a `meter` to assistive tech, named by `label`, else by that text.
 * - the bar is `--moxi-meter-width` (72px) by `--moxi-meter-height` (6px).
 */
export interface MeterElement extends HTMLElement {}

/**
 * `<moxi-ui-harness>`, the mark of a harness: a rounded square with two letters in the
 * harness's colour on a light tint of it, defined by this script. It draws what its
 * attributes carry:
 *
 * - `name` is the harness's name. The five Moxi ships draw their own letters in a kind
 *   colour: claude `Cl` (`--moxi-kind-4`), codex `Cx` (`--moxi-kind-1`), grok `Gk`
 *   (`--moxi-kind-2`), muse `Mu` (`--moxi-kind-3`), antigravity `Ag` (`--moxi-kind-5`).
 *   Each reads `--moxi-harness-<name>` first, so a theme sets a harness's colour in one
 *   line. Any other name draws letters from the name alone (its first letter upper case and
 *   its second lower case; if those are a shipped harness's, the first and last; if those
 *   are too, the first and `x`) in `--moxi-text-dim`; `command` draws `>_` in the same, and
 *   `any` a `*` in an outline. Names separated by commas draw a mark each, side by side.
 * - the tint is 10% of the colour over `--moxi-bg-raised`.
 * - `label` is the display name the page passes; ui holds none. `model` is the model.
 *   The mark is an image to assistive tech named `<label> · <model>` (`label` unset, the
 *   name; `model` unset, the name alone), and the same words are its tooltip.
 * - `size`: `small` (16px), `large` (28px) or `xlarge` (36px); unset, 20px, a row's.
 */
export interface HarnessElement extends HTMLElement {}

/**
 * `<moxi-ui-spark>`, a sparkline, defined by this script: `values`, numbers separated by
 * commas or spaces, drawn evenly from left to right with a dot on the last. An entry that
 * is not a number is a gap in the line. `min` and `max` fix the scale, else it is the
 * values' own; a value past either is held to it. `label` names it as an image; without
 * one it is hidden from assistive tech. It is `--moxi-spark-width` (70px) by
 * `--moxi-spark-height` (18px).
 */
export interface SparkElement extends HTMLElement {}

/**
 * `<moxi-ui-icon>`, one small line glyph, defined by this script. `name` is one of
 * `ICON_NAMES`, or `chevron`, the arrow of a disclosure, which points down and is turned
 * by whoever places it. It is drawn on a 16 px grid in a 1.6 px stroke of `currentColor`,
 * `--moxi-icon-size` (16px) square, and is always hidden from assistive tech: an icon
 * never carries a meaning alone, so the word beside it says it. A name it doesn't know
 * draws nothing and takes no room.
 */
export interface IconElement extends HTMLElement {}

/** The names of `<moxi-ui-icon>`'s set, in the order the kit page shows them. */
export const ICON_NAMES: readonly string[] = ICONS;

/**
 * `<moxi-ui-empty>`, what a section with nothing in it draws, defined by this script: one
 * box on `--moxi-bg-sunken`, the `icon` (a name of `ICON_NAMES`) in a 40 px ring, the bold
 * `line` saying what is empty, the dim `detail` saying what shows here and when, and the
 * page's act in the `act` slot, drawn only when the page puts one there. For empty data
 * only: a missing module or fact draws nothing.
 */
export interface EmptyElement extends HTMLElement {}

/**
 * `<moxi-ui-notice>`, one framed notice, defined by this script. `kind` is `failure` (the
 * problem icon in `--moxi-state-failed`) or `waiting` (the amber diamond); the box is
 * neutral and only that mark takes a colour. Then the bold `summary` and the dim `cause`.
 * What the page puts in the `detail` slot is folded behind a button reading `more`
 * ("Show the detail" when unset; "Show" becomes "Hide" while unfolded), beside a Copy
 * button that copies the detail's text, each child of a slotted element a line.
 */
export interface NoticeElement extends HTMLElement {}

/**
 * The kit's stylesheet, for a page to add to its own shadow root (first in a Lit page's
 * `static styles`): the page's column, header and toolbar, sections and their box, the
 * table frame, its label row and group rows, chips, buttons, tiles and links, each a class
 * starting `moxi-`. It draws only with the theme's tokens. On the stacked card at 720 px
 * and under, a cell's `data-label` is shown before its content: the page sets it, the row
 * knows nothing of it.
 */
export const kitStyles: CSSStyleSheet = kitSheet();

/**
 * `<moxi-ui-popover>`, a box of the page's own content that hangs beside a control, defined
 * by this script. It shows while it is in the document and decides nothing:
 *
 * - its children are its content; `label` names it, a `dialog` to assistive tech.
 * - `anchor` is the element it hangs from, and `line` the box it must not cover, such as
 *   the anchor's row (the anchor itself when unset). It goes under the line, else over it,
 *   else beside the anchor, centred on the anchor and kept inside the window, and goes
 *   again when its size or the window's changes or anything scrolls. With no anchor it is
 *   out of sight.
 * - `reveal()` scrolls the window, when the anchor is near its foot or under its top edge,
 *   so the popover opens under its line at its height now; a page calls it once its content
 *   is in.
 * - Escape, or a press outside it and its anchor, sends `moxi-popover-close` with its
 *   `reason`, bubbling and crossing shadow roots. The page removes it, or keeps it. It
 *   moves no focus.
 * - it is `--moxi-popover-width` (460px) wide, at most the window's width, and at most
 *   `--moxi-popover-height` (`min(70vh, 640px)`) tall, its content scrolling past that.
 */
export interface PopoverElement extends HTMLElement {
  anchor: Element | null;
  line: Element | null;
  /** Places it beside its anchor, as the window is now. */
  place(): void;
  reveal(): void;
}

/** The detail of `moxi-popover-close`: Escape, or a press outside the popover and its anchor. */
export interface PopoverClose {
  reason: "escape" | "outside";
}

/**
 * `<moxi-ui-switch>`, a segmented switch, one choice of a few, defined by this script. Each
 * `<moxi-ui-segment>` child is one choice, in order, its `value` what it stands for and its
 * own children its words. It draws what it carries and decides nothing:
 *
 * - the segment whose `value` is the switch's `value` is the chosen one, outlined in
 *   `--moxi-accent`; the others are dim. `label` names the switch, a `radiogroup` to
 *   assistive tech whose segments are its radios. `disabled` turns the whole switch off.
 * - a click on another segment, or Space or Enter on it, sends `moxi-switch-change` with
 *   its `value`, bubbling and crossing shadow roots. The page sets the switch's `value`.
 * - the switch is one tab stop, the chosen segment, else the first. The arrow keys step the
 *   choice, wrapping at the ends, and Home and End go to the first and the last: each moves
 *   the focus and sends the change, as a radio group's keys do.
 */
export interface SwitchElement extends HTMLElement {}

/** `<moxi-ui-segment>`, one choice of `<moxi-ui-switch>`; its `value` is listed there. */
export interface SegmentElement extends HTMLElement {}

/** The detail of `moxi-switch-change`: the picked segment's `value`. */
export interface SwitchChange {
  value: string;
}

/**
 * `<moxi-ui-toggle>`, an on/off switch, defined by this script; for one choice of a few,
 * take `<moxi-ui-switch>`. It draws what it carries and decides nothing:
 *
 * - the element itself is the switch: `role="switch"`, `aria-checked`, its name and its
 *   one tab stop are on it, beside the page's own attributes.
 * - `on` present, it is on: its ground and edge `--moxi-text`, its knob at the right;
 *   absent, it is off, edged in `--moxi-text-dim`, its knob at the left. With
 *   `tone="danger"` it is `--moxi-danger` while on; any other tone draws as unset.
 * - `label` names it, as `aria-label`; unset or blank, the name the page gave it stands.
 *   `disabled` takes its tab stop away, marks it `aria-disabled` and sends nothing.
 * - a click, or Space or Enter pressed once with no modifier, sends `moxi-toggle-change`
 *   with the state asked for, bubbling and crossing shadow roots. The page sets or takes
 *   away `on`; the toggle never changes by itself. Space does not scroll the page.
 * - it is 36 by 20 px; `hidden` hides it.
 */
export interface ToggleElement extends HTMLElement {}

/** The detail of `moxi-toggle-change`: the state a press asked for. */
export interface ToggleChange {
  on: boolean;
}

declare global {
  interface HTMLElementTagNameMap {
    "moxi-ui-markdown": MarkdownElement;
    "moxi-ui-frame": FrameElement;
    "moxi-ui-form": FormElement;
    "moxi-ui-row": RowElement;
    "moxi-ui-rail": RailElement;
    "moxi-ui-mark": MarkElement;
    "moxi-ui-tabs": TabsElement;
    "moxi-ui-tab": TabElement;
    "moxi-ui-meter": MeterElement;
    "moxi-ui-harness": HarnessElement;
    "moxi-ui-icon": IconElement;
    "moxi-ui-empty": EmptyElement;
    "moxi-ui-notice": NoticeElement;
    "moxi-ui-spark": SparkElement;
    "moxi-ui-popover": PopoverElement;
    "moxi-ui-switch": SwitchElement;
    "moxi-ui-segment": SegmentElement;
    "moxi-ui-toggle": ToggleElement;
  }
}

/** What a list key does: `next` (`j`), `previous` (`k`), `read` (Enter), `popOut` (`o`),
 * `find` (`/`) and `close` (Escape). */
export type ListKey = "next" | "previous" | "read" | "popOut" | "find" | "close";

/** What each list key does on the page; a key with no handler is not taken. */
export type ListKeyHandlers = Partial<Record<ListKey, () => void>>;

/** The list keys a page has taken: the key line that names them, and `stop()`, which lets
 * them go. */
export interface ListKeys {
  /** The key line for the keys taken, as `j k move, Enter read, o pop out, / find, Esc
   * close`, leaving out each not taken; empty when none is. */
  line: string;
  stop(): void;
}

/** A toast's one action: its words (`Undo`, `Show`) and what pressing it does. */
export interface ToastAction {
  label: string;
  run: () => void;
}

/** A toast that is shown: `close()` takes it away at once. */
export interface ToastHandle {
  close(): void;
}

/** One of the shell's pins, as `pins` gives it. */
export interface Pin {
  /** Lower-case words joined by hyphens: the kind of thing pinned. */
  kind: string;
  /** The thing's id within its kind. */
  key: string;
  /** The words a page shows for it. */
  label: string;
  /** When it was pinned, UTC, `YYYY-MM-DDTHH:MM:SSZ`. */
  at: string;
}

/** What `pin` and `unpin` resolve with: `ok`, or the refusal's words in `text` ("" when
 * `ok`). */
export interface PinAnswer {
  ok: boolean;
  text: string;
}

/** The `localStorage` item that holds the session key the sign-in page stored. */
const KEY_STORAGE = "moxi-ui-key";
const DEFINE_MS = 5_000;
const MODES: readonly string[] = ["system", "light", "dark"];
const THEME_NAME = /^[a-z0-9]+(-[a-z0-9]+)*$/;

interface ModuleRow {
  name: string;
  state: string;
  page: boolean;
  /** The paths of its confirmed acts, from its page's export. */
  confirmed?: string[];
  components: ComponentInfo[];
  /** Each with its `title` and the `home_as` it declared, or null where those don't hold. */
  refused: Array<{ name: string; reason: string; title: string | null; home_as: string | null }>;
  /** Whether its page is one the phone reads, the gateway reaching every read it needs. */
  has_phone_page?: boolean;
  /** Whether the phone runs an act of its page's: that, with an act the gateway reaches. */
  has_phone_acts?: boolean;
}

interface ModulesValue {
  contracts: number[];
  modules: ModuleRow[];
}

/** What the gateway's shell document said when it was sent; the desktop's says nothing. */
const here = gatewayInfo(document.documentElement.dataset);

let view: ModulesValue = { contracts: [CONTRACT], modules: [] };
// The modules value last taken, as `same` spells it.
let taken: string | null = null;
let signedOut = false;
const watchers = new Set<() => void>();
const sessionWatchers = new Set<(signedIn: boolean) => void>();

function key(): string | null {
  try {
    return localStorage.getItem(KEY_STORAGE);
  } catch {
    return null;
  }
}

function setSignedOut(out: boolean): void {
  if (signedOut === out) return;
  signedOut = out;
  for (const fn of [...sessionWatchers]) fn(!out);
}

function markSignedOut(): void {
  setSignedOut(true);
}

function row(module: string): ModuleRow | undefined {
  return view.modules.find((item) => item.name === module);
}

/** A JSON value's text with each object's keys in order, so two answers that hold one
 * value spell it alike. */
function same(value: unknown): string {
  return JSON.stringify(value, (_key, item: unknown) => (
    typeof item === "object" && item !== null && !Array.isArray(item)
      ? Object.fromEntries(Object.entries(item).sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0)))
      : item));
}

/** Takes a modules value, from `/m/ui/api/modules` or the push stream's `ui.modules`, and
 * tells each watcher. A value the same as the one last taken, `at` and all, as the stream
 * sends on opening after the first read, tells none: nothing in it is new, so the shell
 * starts no second review read for it. */
function take(value: unknown): void {
  if (typeof value !== "object" || value === null) return;
  const { contracts, modules } = value as Partial<ModulesValue>;
  if (!Array.isArray(modules)) return;
  const text = same(value);
  if (text === taken) return;
  taken = text;
  view = {
    contracts: Array.isArray(contracts) && contracts.length ? contracts : [CONTRACT],
    modules: modules.filter((item) => typeof item?.name === "string"),
  };
  for (const fn of [...watchers]) fn();
}

// --- the band: on the phone, whether the computer answers --------------------------------

let reach: Reach = "up";
let lastAnswered: Date | null = null;

/** Notes what one answer, or the lack of one, says about reaching the gateway. */
function heard(next: Reach): void {
  if (!here.gateway) return;
  if (next === "up") lastAnswered = new Date();
  reach = next;
  const band = document.getElementById("moxi-band");
  if (band === null) return;
  const text = bandText(reach, location.hostname, lastAnswered, times);
  band.textContent = text;
  band.hidden = text === "";
}

/** `open`, telling the band what the push stream hears: any event is an answer. */
function watched(open: Opener): Opener {
  return (topics, handlers) => open(topics, {
    event(name, raw) {
      heard("up");
      handlers.event(name, raw);
    },
    end(ending) {
      const next = endingReach(ending);
      if (next !== null) heard(next);
      handlers.end(ending);
    },
  });
}

/** The page root's mark while reads that decide its layout are out: their count. */
const READING_MARK = "data-reading";
const reading = new ReadingCount((count) => {
  const root = document.getElementById("moxi-panel") ?? document.documentElement;
  if (count > 0) root.setAttribute(READING_MARK, String(count));
  else root.removeAttribute(READING_MARK);
}, (fn, ms) => setTimeout(fn, ms));

const push = new TabPush(here.gateway ? watched(fetchOpener(key, true)) : fetchOpener(key), markSignedOut);

// --- the contract -----------------------------------------------------------------------

/** Whether this page came through the gateway, on the phone. A component hides there what
 * the phone can't reach, such as a desk-only act. */
export function gateway(): boolean {
  return here.gateway;
}

/** Whether the phone runs confirmed acts here: true on the gateway only while the shell
 * mounts them, as it stood when the page loaded. Where it is false a component may label
 * an act "at the desk"; `confirm` then shows where to do it. */
export function gatewayActs(): boolean {
  return here.acts;
}

let takeLine: ((page: Element, text: unknown) => void) | null = null;

/**
 * On the phone, sets the sentence `page` adds to the shell's line under the top line, after
 * `This phone reads only here.`; null takes it away. Where the phone can act on the page
 * and the line is absent, the sentence stands there alone, so it says what the phone
 * doesn't do on the page either way; a sentence that is only about acts is not set there.
 * `page` is the page's own element or any element inside it, its shadow roots included.
 * The shell takes it only from the page it placed last, which it holds before it connects
 * it, so a page may call this while it connects; it clears the sentence whenever the panel
 * changes, so a call from a page left behind marks nothing. At the desk it does nothing.
 */
export function phoneLine(page: Element, text: string | null): void {
  if (!here.gateway || takeLine === null) return;
  takeLine(page, text);
}

/** Whether `module` is installed and present. */
export function installed(module: string): boolean {
  return row(module)?.state === "present";
}

/** The components `module` declares that the shell can place; empty when it is not
 * installed. */
export function components(module: string): ComponentInfo[] {
  if (!installed(module)) return [];
  return (row(module)?.components ?? []).map((item) => ({
    ...item,
    attributes: item.attributes.map((attr) => ({ ...attr, values: [...attr.values] })),
  }));
}

function confirmedAct(module: string, target: string): boolean {
  return isConfirmed(row(module)?.confirmed ?? [], module, target);
}

/**
 * A request to `module`'s page, `path` relative to `/m/<module>/` (`"api/items?x=1"`).
 * With `body` it is a POST of that object as JSON; without, a GET. It sends the session
 * key, never retries, and never throws for an answer: a refusal is its status, and a
 * network failure is status 0. It throws a TypeError for a path that leaves
 * `/m/<module>/`, a body that is not an object, or a confirmed act's path, which only
 * `confirm` sends, after the user confirms it.
 */
export async function api(module: string, path: string, body?: object): Promise<ApiResult> {
  const target = apiTarget(module, path, location.origin);
  if (body !== undefined && (typeof body !== "object" || body === null)) {
    throw new TypeError("api body is an object, sent as JSON");
  }
  if (confirmedAct(module, target)) {
    throw new TypeError(`api path ${JSON.stringify(path)} is a confirmed act of ${module}: send it with confirm`);
  }
  const value = key();
  if (!value) {
    markSignedOut();
    return { status: 403, data: null };
  }
  const headers: Record<string, string> = { "X-Moxi-Key": value, Accept: "application/json" };
  const init: RequestInit = { headers, credentials: "same-origin", cache: "no-store" };
  if (body !== undefined) {
    init.method = "POST";
    headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(body);
  }
  const end = body === undefined ? reading.begin() : null;
  try {
    return await fetched(target, init);
  } finally {
    end?.();
  }
}

async function fetched(target: string, init: RequestInit): Promise<ApiResult> {
  let answer: Response;
  let text: string;
  try {
    answer = await fetch(target, init);
    text = await answer.text();
  } catch {
    heard("away");
    return { status: 0, data: null };
  }
  heard(reachOf(answer.status, (answer.headers.get("Content-Type") ?? "").includes("json")));
  // The shell's refusal of the cookie or the key is an empty 403, on the phone one with the
  // gateway's mark (`endsSession`). One that answers a key another sign-in has replaced
  // since it was sent says nothing of the session now.
  const sent = new Headers(init.headers).get("X-Moxi-Key");
  if (endsSession(here.gateway, { status: answer.status, empty: text === "", marked: refusalMarked(answer.headers),
                                  sent, stored: key() })) markSignedOut();
  let data: any = null;
  if (text !== "" && (answer.headers.get("Content-Type") ?? "").includes("json")) {
    try {
      data = JSON.parse(text);
    } catch {
      data = null;
    }
  }
  return { status: answer.status, data };
}

/**
 * Sends `file` whole as the body of `module`'s upload route at `path` (relative to
 * `/m/<module>/`, its query included: `"api/files?n=1"`), with the session key and
 * `Content-Type: application/octet-stream`, which an upload route asks for. `onProgress`
 * hears the bytes sent so far and the body's size as it goes. Like `api`, it never retries
 * and never throws for an answer: it resolves with the status and the answer's JSON, and
 * a network failure is status 0. It throws a TypeError for a path that leaves
 * `/m/<module>/`.
 */
export function upload(module: string, path: string, file: Blob,
                       onProgress?: (sent: number, total: number) => void): Promise<ApiResult> {
  const target = apiTarget(module, path, location.origin);
  const value = key();
  if (!value) {
    markSignedOut();
    return Promise.resolve({ status: 403, data: null });
  }
  // fetch reports no upload progress; XMLHttpRequest's upload events do.
  return new Promise((resolve) => {
    const request = new XMLHttpRequest();
    request.open("POST", target);
    request.setRequestHeader("X-Moxi-Key", value);
    request.setRequestHeader("Accept", "application/json");
    request.setRequestHeader("Content-Type", "application/octet-stream");
    if (onProgress) {
      request.upload.onprogress = (event) => onProgress(event.loaded, event.lengthComputable ? event.total : file.size);
    }
    request.onload = () => {
      const json = (request.getResponseHeader("Content-Type") ?? "").includes("json");
      heard(reachOf(request.status, json));
      const text = request.responseText;
      const marked = refusalMarked({ get: (name) => request.getResponseHeader(name) });
      if (endsSession(here.gateway, { status: request.status, empty: text === "", marked, sent: value,
                                      stored: key() })) markSignedOut();
      let data: any = null;
      if (text !== "" && json) {
        try {
          data = JSON.parse(text);
        } catch {
          data = null;
        }
      }
      resolve({ status: request.status, data });
    };
    request.onerror = request.onabort = request.ontimeout = () => {
      heard("away");
      resolve({ status: 0, data: null });
    };
    request.send(file);
  });
}

/**
 * Runs `module`'s confirmed act at `path` (relative to `/m/<module>/`) with `body`, once
 * the user confirms it. It shows `<moxi-ui-confirm>`, a sheet with the module's title,
 * the component's `sheet` lines and the body. On Confirm it mints a key from 32 random
 * bytes, posts the body once with it as `Idempotency-Key`, and resolves with the
 * outcome: `{outcome: "accepted", status}` with the module's status path (relative to
 * its page), `{outcome: "refused", code, text}` when the act was not done, or
 * `{outcome: "unknown", text}` when the module may have acted. Cancel resolves
 * `{outcome: "cancelled"}` and sends nothing. It never retries and never throws for an
 * answer. It throws a TypeError for a path that leaves `/m/<module>/` or is not one of
 * the module's confirmed acts, a body that is not an object, or lines that are not
 * strings.
 *
 * On the phone, where `gatewayActs` is true, the gateway first stores the act and the
 * sheet shows the body it stored; Confirm has the gateway send it, once. Where
 * `gatewayActs` is false, or the gateway answers that acts are no longer mounted, the
 * sheet has no Confirm: it says to do the act at the desk and why, sends nothing further,
 * and its Close resolves `{outcome: "desk", text}`.
 */
export async function confirm(module: string, path: string, body: object,
                              sheet: readonly string[] = []): Promise<ConfirmOutcome> {
  const target = apiTarget(module, path, location.origin);
  if (typeof body !== "object" || body === null) throw new TypeError("confirm's body is an object, sent as JSON");
  if (!Array.isArray(sheet) || !sheet.every((line) => typeof line === "string")) {
    throw new TypeError("confirm's sheet is a list of lines");
  }
  if (!confirmedAct(module, target)) {
    throw new TypeError(`confirm path ${JSON.stringify(path)} is not a confirmed act of ${module}`);
  }
  // The bytes are fixed now: what the sheet shows is what is sent, once.
  const data = JSON.stringify(body);
  const title = components(module).find((item) => item.name === "page")?.title ?? module;
  const lines = [...sheet];
  const sheetFor = (): HTMLElementTagNameMap["moxi-ui-confirm"] => {
    const element = document.createElement("moxi-ui-confirm");
    document.body.append(element);
    return element;
  };
  if (here.gateway) {
    return await gatewayConfirm(here, location.hostname, module, pagePath(module, target), body, {
      post: (path, sent) => gatewayPost(path, sent),
      ask: async (shown, send) => await sheetFor().ask({ title, lines, body: shown }, send, mayHaveActed),
      desk: (pointer) => sheetFor().ask({ title, lines, body, desk: pointer }),
    });
  }
  return await sheetFor().ask<ConfirmOutcome>({ title, lines, body }, async () => {
    const value = key();
    if (!value) {
      markSignedOut();
      return { outcome: "refused", code: 403, text: SIGNED_OUT };
    }
    const headers: Record<string, string> = {
      "X-Moxi-Key": value, Accept: "application/json", "Content-Type": "application/json",
      "Idempotency-Key": mintKey(),
    };
    const answer = await fetched(target, { method: "POST", headers, body: data,
                                           credentials: "same-origin", cache: "no-store" });
    return outcomeOf(answer.status, answer.data);
  }, mayHaveActed);
}

/** A send that failed in the browser: the module may have acted. */
function mayHaveActed(): ConfirmOutcome {
  return { outcome: "unknown", text: MAY_HAVE_ACTED };
}

/** The sheet `confirmRun` shows. */
export interface RunSheet {
  /** The sheet's title: what the act does, or the page's name. */
  title: string;
  /** Each plain line a paragraph; a run of lines marked `added`, `removed` or `same` is
   * drawn as one block of a change, each line with its sign. */
  lines: readonly SheetLine[];
  /** The confirming button's words (`Replace the file`, `Move in`); `Confirm` when not
   * given. */
  label?: string;
}

/** What `confirmRun` resolves with: `done` with what `run` gave, `cancelled` when the
 * sheet was closed and `run` never ran, or `desk` on the phone, where nothing ran. */
export type RunOutcome<T> =
  | { outcome: "done"; value: T }
  | { outcome: "cancelled" }
  | { outcome: "desk"; text: string };

/**
 * Asks before an act the page runs itself (a page job's start through `api`), in
 * `<moxi-ui-confirm>`, the sheet `confirm` shows: the title, the lines and Cancel beside
 * the confirming button. The button runs `run` once and the sheet waits for it, then
 * closes and resolves `{outcome: "done", value}`; when `run` fails, the sheet closes and
 * the promise rejects with its error. Cancel and Escape resolve `{outcome: "cancelled"}`
 * and `run` never runs. On the phone the sheet has no confirming button: it says the act is
 * done at the desk, and its Close resolves `{outcome: "desk", text}`. It throws a
 * TypeError for a title that is not a string, lines that are not sheet lines, or a `run`
 * that is not a function.
 */
export async function confirmRun<T>(sheet: RunSheet, run: () => Promise<T>): Promise<RunOutcome<T>> {
  if (typeof sheet !== "object" || sheet === null || typeof sheet.title !== "string") {
    throw new TypeError("confirmRun's sheet has a title");
  }
  if (!isSheetLines(sheet.lines)) {
    throw new TypeError("confirmRun's lines are strings or {text, mark} with mark added, removed or same");
  }
  if (sheet.label !== undefined && (typeof sheet.label !== "string" || sheet.label === "")) {
    throw new TypeError("confirmRun's label is words");
  }
  if (typeof run !== "function") throw new TypeError("confirmRun runs a function");
  const element = document.createElement("moxi-ui-confirm");
  document.body.append(element);
  const info = { title: sheet.title, lines: [...sheet.lines], label: sheet.label };
  if (here.gateway) {
    return await element.ask({ ...info, desk: [DESK_RUN] }) as RunOutcome<T>;
  }
  // The sheet resolves only `done`, `cancelled` or `desk` here: `run`'s value is wrapped.
  return await element.ask<RunOutcome<T>>(info, async () => ({ outcome: "done", value: await run() })) as RunOutcome<T>;
}

/** One POST of `body` to the gateway's own `path`, with the session key. */
async function gatewayPost(path: string, body: object): Promise<ApiResult> {
  const value = key();
  if (!value) {
    markSignedOut();
    return { status: 403, data: null };
  }
  const headers = { "X-Moxi-Key": value, Accept: "application/json", "Content-Type": "application/json" };
  return await fetched(path, { method: "POST", headers, body: JSON.stringify(body),
                               credentials: "same-origin", cache: "no-store" });
}

/**
 * Calls `fn` with each value of `module`'s topic `topic`: first its current value, then
 * each value that replaces it. Returns the function that ends the subscription; call it
 * in `disconnectedCallback`.
 */
export function subscribe(module: string, topic: string, fn: (data: any) => void): () => void {
  checkName("module", module);
  checkName("topic", topic);
  if (typeof fn !== "function") throw new TypeError("subscribe takes a function");
  const first = reading.firstValue(fn);
  const stop = push.hub.add(`${module}.${topic}`, first.listener);
  return () => {
    first.stopped();
    stop();
  };
}

/**
 * Runs `read` after `ms` milliseconds: a read the page has decided on but waits to send,
 * such as a list read again a while after a topic value, or a field's value read once
 * typing stops. The page root's mark counts it from now until a turn after what `read`
 * gives (its promise) has settled, so a press waits through the wait as well as the read.
 * Gives the function that cancels it: before `read` has run, `read` never runs and the
 * mark lets it go; after, it does nothing. Call it where the page would `clearTimeout`,
 * and in `disconnectedCallback`.
 */
export function readLater(read: () => unknown, ms: number): () => void {
  return reading.deferred(read, ms);
}

/**
 * Places `module`'s component `name` at the end of `host`, with `attrs` as its HTML
 * attributes, once its script has defined it. Gives the element, or null when the
 * module is not installed, does not declare the component, asks for a contract this
 * shell does not place, or its script fails to load or to define the element. Throws a
 * TypeError for an attribute the component does not declare, a value not of its type,
 * or a required one left out. A page also takes `route`, its part of the URL after
 * `/m/<module>/`, which the shell gives it.
 */
export async function place(host: Element, module: string, name: string,
                            attrs: Record<string, string> = {}): Promise<Element | null> {
  return placeMade(host, module, name, attrs, () => {});
}

/** `place`, with `made` given the element after its attributes are set and before it is
 * appended, so the shell holds a page before it connects. */
async function placeMade(host: Element, module: string, name: string, attrs: Record<string, string>,
                         made: (element: Element) => void): Promise<Element | null> {
  checkName("module", module);
  checkName("component", name);
  const info = components(module).find((item) => item.name === name);
  if (info === undefined || !view.contracts.includes(info.contract)) return null;
  checkAttributes(info, attrs);
  const url = scriptUrl(info, module, location.origin);
  if (url === null) return null;
  const end = reading.begin();
  try {
    return await placeElement(host, info, url, module, name, attrs, made);
  } finally {
    end();
  }
}

/** Loads `url`, waits for it to define the component's element, and appends one to `host`;
 * null when the script fails to load or to define it in time. */
async function placeElement(host: Element, info: ComponentInfo, url: string, module: string, name: string,
                            attrs: Record<string, string>, made: (element: Element) => void): Promise<Element | null> {
  try {
    await import(url);
    let timer: ReturnType<typeof setTimeout> | undefined;
    const late = new Promise<false>((resolve) => { timer = setTimeout(() => resolve(false), DEFINE_MS); });
    const defined = await Promise.race([customElements.whenDefined(info.element).then(() => true), late]);
    clearTimeout(timer);
    if (!defined) return null;
  } catch (err) {
    console.error(`moxi: ${module}'s ${name} could not load`, err);
    return null;
  }
  const element = document.createElement(info.element);
  for (const [attr, value] of Object.entries(attrs)) element.setAttribute(attr, value);
  made(element);
  host.append(element);
  return element;
}

let showPanel: ((module: string, route: string) => void) | null = null;

const gate = new Gate(history, () => location.pathname + location.search + location.hash);

/** Shows `module`'s panel at `route` (relative to `/m/<module>/`) in the shell's one
 * document, with a new history entry; in the window form, a route of the page shown
 * stays in that form. While a page holds (`holdLeave`), it asks that page
 * first and moves only when the page says go. */
export function navigate(module: string, route = ""): void {
  const target = panelTarget(module, route, location.origin);
  gate.move(() => {
    if (showPanel === null) {
      location.assign(target.url);
      return;
    }
    const url = inWindowOf(module) ? windowPath(target.url) : target.url;
    history.pushState(null, "", url);
    showPanel(module, target.route);
  });
}

/** Whether the window form shows `module`'s page. */
function inWindowOf(module: string): boolean {
  const at = where(location.pathname);
  return at !== null && at.windowed && at.module === module;
}

/**
 * Whether the page is shown in the shell's window form, which a pop-out opens at
 * `/w/<module>/<route>`: the page alone under one line naming it and the item it reads,
 * with `Back into the page`. The page shows the route as it would at `/m/<module>/`; in
 * the window form `navigate` within the page and `setAddress` keep the form. A page
 * hides its pop-out there.
 */
export function inWindow(): boolean {
  return where(location.pathname)?.windowed === true;
}

/**
 * Takes the list keys on the document, each calling the page's handler in `on`: `j` and
 * `k` walk the list, Enter reads (unless the focus is on a button or link, which Enter
 * presses), `o` pops out, `/` goes to find and Escape closes. They are quiet while a field
 * is typed in, where Escape leaves the field, while the kit's dialog is open, where
 * Escape closes the dialog alone, while the shell's band of pages is open at a phone's
 * width, where Escape closes the band alone, and while a `<moxi-ui-popover>` shows, where
 * Escape is the popover's alone; a key with Ctrl, Meta or Alt stays the browser's. Wider
 * than a phone the shown band takes none of them. On the phone, through the gateway, and
 * in the window form no key is taken and the line is empty. Call `stop()` in
 * `disconnectedCallback`.
 */
export function listKeys(on: ListKeyHandlers): ListKeys {
  if (here.gateway || inWindow()) return { line: "", stop: () => {} };
  return startKeys(on);
}

/**
 * Shows a toast at the window's bottom left saying `text` (each run between backticks
 * drawn as code), with `action` when given: one button with the action's words, which
 * runs its `run` once and takes the toast away. Toasts stack upward, the newest at the
 * bottom, at most three; a fourth sends the oldest away. Each leaves on its own timer,
 * six seconds from when it shows, and stays while the pointer is over it or the focus is
 * in it. A page may raise one at any time, not only after the user's own act. Gives the
 * toast's handle. Throws a TypeError for empty text or an action without words or `run`.
 */
export function toast(text: string, action?: ToastAction): ToastHandle {
  if (typeof text !== "string" || text.trim() === "") throw new TypeError("a toast says something");
  if (action !== undefined) {
    if (typeof action !== "object" || action === null || !isActionLabel(action.label)) {
      throw new TypeError("a toast's action has its words in label");
    }
    if (typeof action.run !== "function") throw new TypeError("a toast's action has its handler in run");
  }
  return showToast(text, action ?? null);
}

/**
 * Opens `module`'s `route` (relative to `/m/<module>/`) in its own window, in the shell's
 * window form, and gives that window, or null when the browser opened none. Popping out
 * the same route again comes back to its window. On the phone, through the gateway, it
 * opens nothing and gives null: the pop-out is the desk's. Throws a TypeError for a
 * route that leaves `/m/<module>/`.
 */
export function popOut(module: string, route = ""): Window | null {
  const target = panelTarget(module, route, location.origin);
  if (here.gateway) return null;
  return window.open(windowPath(target.url), windowName(module, target.route),
                     `popup,width=${POP_OUT_WIDTH_PX},height=${POP_OUT_HEIGHT_PX}`);
}

/**
 * Holds the page shown in place while it has changes not saved. Every move off it (a link
 * in the shell, `navigate`, Back and Forward) then calls `ask(go)` and does nothing else;
 * the page asks in its own words and calls `go()` to leave, which releases the hold and
 * makes the move. The shell's own redraw on a modules or session event waits for the
 * release, and a load of another document gets the browser's own prompt. One page holds
 * at a time. Gives the function that releases the hold: call it when no change is left
 * and in `disconnectedCallback`.
 */
export function holdLeave(ask: (go: () => void) => void): () => void {
  return gate.hold(ask);
}

/**
 * Writes the page's own address, `route` relative to `/m/<module>/` (`/w/<module>/` in
 * the window form), in place of the current history entry, keeping its state, so Back
 * leaves the page. The shell takes the
 * page as still the one placed: it neither draws it again nor asks it. Throws a TypeError
 * for a module whose panel is not the one shown, or a route that leaves `/m/<module>/`.
 */
export function setAddress(module: string, route = ""): void {
  const target = panelTarget(module, route, location.origin);
  if (where(location.pathname)?.module !== module) {
    throw new TypeError(`setAddress writes the shown panel's own address, and ${module}'s panel is not shown`);
  }
  gate.setAddress(inWindowOf(module) ? windowPath(target.url) : target.url);
}

/** Sets the shell document's theme mode and, when `name` is given, its theme, until the
 * document is next loaded, when the shell sets both from the `ui` settings `theme.mode`
 * and `theme.palette`. A name theme.css has no block for shows the default theme. For the
 * settings view, after it writes either setting. */
export function setTheme(mode: ThemeMode, name?: string): void {
  if (!MODES.includes(mode)) throw new TypeError(`theme mode ${JSON.stringify(mode)} is not system, light or dark`);
  if (name !== undefined && !THEME_NAME.test(name)) {
    throw new TypeError(`theme name ${JSON.stringify(name)} is not lower-case words joined by hyphens`);
  }
  document.documentElement.dataset.theme = mode;
  if (name !== undefined) document.documentElement.dataset.themeName = name;
}

/** The forms in the zone and clock the shell's document was served with (its root's
 * `data-time-zone` and `data-clock`, read at each call), so a page shows every time by the
 * core's time settings. With neither on the root, the browser's own zone and clock. */
export const times: Times = timesOf;

/** The forms in a zone and clock given, for a model's test: `timesFor({zone:
 * "Asia/Kolkata", clock: "12-hour"})`. A zone the browser's `Intl` doesn't know is the
 * browser's own zone. */
export function timesFor(settings?: TimeSettings): Times {
  return timesForOf(settings);
}

/** A length of time, the same in every zone and clock: `lengthS` seconds, or with
 * `lengthS` null the time from `span.start` to `span.end`, cut down to the unit shown:
 * `0m` for zero or less, `<1m`, `14m`, `3h 05m` (or `3h`), `13h`, `2d 4h` (or `2d`),
 * `12d`. A length or a moment that is no time comes back as given. */
export function duration(lengthS: number | null, span?: TimeSpan): string {
  return durationOf(lengthS, span);
}

/**
 * How long a page has waited since it was connected, for a line it shows only after a
 * while (`Reading…` once its first read has been out 400 ms). `start(onDue)`, from
 * `connectedCallback`, notes the time and arms a timer that calls `onDue` after `dueMs`;
 * `waitedMs()`, from `render`, is the time since on the monotonic clock
 * (`performance.now()`), and never less than `dueMs` once that timer has fired, so the
 * render the timer asks for always finds the wait due; `stop()`, from
 * `disconnectedCallback`, clears the timer.
 */
export class WaitClock {
  readonly dueMs: number;
  #sinceMs = performance.now();
  #fired = false;
  #timer: ReturnType<typeof setTimeout> | undefined;

  constructor(dueMs: number) {
    this.dueMs = dueMs;
  }

  start(onDue: () => void): void {
    this.stop();
    this.#sinceMs = performance.now();
    this.#fired = false;
    this.#timer = setTimeout(() => {
      this.#timer = undefined;
      this.#fired = true;
      onDue();
    }, this.dueMs);
  }

  stop(): void {
    clearTimeout(this.#timer);
    this.#timer = undefined;
  }

  waitedMs(): number {
    return waitedMs(this.#sinceMs, performance.now(), this.dueMs, this.#fired);
  }
}

// --- the gateway's worker ------------------------------------------------------------------

const WORKER_URL = "/sw.js";

interface ScriptUrlPolicies {
  createPolicy(name: string, rules: { createScriptURL(url: string): string }): { createScriptURL(url: string): unknown };
}

/** The gateway's worker's URL through `moxi-worker`, a policy of this file's own that
 * passes `/sw.js` and throws for any other URL: the gateway's policy requires Trusted
 * Types for scripts. A browser without Trusted Types takes the string. No component sees
 * the policy. */
function workerUrl(): string {
  const types = (globalThis as { trustedTypes?: ScriptUrlPolicies }).trustedTypes;
  return types === undefined ? WORKER_URL : types.createPolicy("moxi-worker", {
    createScriptURL(given: string): string {
      if (given !== WORKER_URL) throw new TypeError(`moxi-worker passes only ${WORKER_URL}, not ${given}`);
      return given;
    },
  }).createScriptURL(WORKER_URL) as string;
}

/** Registers the gateway's worker without waiting for it, on every load the start doesn't
 * hold (a held load registers it through the hold), so a sign-in that cleared the
 * origin's storage gets it back. */
function registerWorker(): void {
  if (!("serviceWorker" in navigator)) return;
  try {
    navigator.serviceWorker.register(workerUrl(), { scope: "/" }).catch((err: unknown) => {
      console.warn("moxi: the gateway's worker didn't register", err);
    });
  } catch (err) {
    console.warn("moxi: the gateway's worker didn't register", err);
  }
}

/** On the gateway, the start of a tab whose controller is a worker at a script URL other
 * than `/sw.js` holds (`takeover.ts`): it registers `/sw.js` and waits for one of the
 * hold's ends before the shell sends any fetch of its own. A tab with no controller, or
 * under `/sw.js`, registers it as it starts, without waiting. */
async function startWorker(): Promise<void> {
  if (!("serviceWorker" in navigator)) return;
  const container = navigator.serviceWorker;
  const first = container.controller;
  const own = new URL(WORKER_URL, location.origin).href;
  if (first === null || !holds(first, own)) {
    registerWorker();
    return;
  }
  const why = await hold(container, first, own, () => container.register(workerUrl(), { scope: "/" }));
  if (why === "refused" || why === "redundant") console.warn("moxi: the gateway's worker didn't take this tab:", why);
}

// --- pins -------------------------------------------------------------------------------

/** The pins last heard, as `same` spells them, while any caller of `pins` listens; null
 * before the first value and while none listens. */
let pinsText: string | null = null;
let pinsHeld: Pin[] = [];
const pinsCallers = new Set<{ fn: (pins: Pin[]) => void }>();
let pinsStop: (() => void) | null = null;
let pinsPushRevision = 0;
/** The whole value last heard, `{pins, state, aside}`, for the shell's Pinned section,
 * which shares the one subscription with `pins`; null before the first value. */
let pinsWholeText: string | null = null;
let pinsWholeHeld: PinsValue | null = null;
const pinsWholeCallers = new Set<{ fn: (value: PinsValue) => void }>();

/** Takes a value of `ui.pins`, or the pin act's answer, and tells each caller of `pins`
 * when its list differs from the one last heard, and each caller of `pinsValue` when the
 * whole value does. */
function takePins(value: unknown): void {
  if (pinsStop === null) return;
  const list = pinsOf(value);
  if (list === null) return;
  const whole = pinsValueOf(list, value);
  const wholeText = same(whole);
  if (wholeText !== pinsWholeText) {
    pinsWholeText = wholeText;
    pinsWholeHeld = whole;
    for (const caller of [...pinsWholeCallers]) caller.fn(copyPinsValue(whole));
  }
  const text = same(list);
  if (text === pinsText) return;
  pinsText = text;
  pinsHeld = list;
  for (const caller of [...pinsCallers]) caller.fn(pinsHeld.map((item) => ({ ...item })));
}

/** A TypeError unless `value` is a string that is not blank. */
function wordArgument(call: string, name: string, value: unknown): void {
  if (typeof value !== "string" || value.trim() === "") throw new TypeError(`${call} takes ${name} as a string that is not blank`);
}

/**
 * Calls `fn` with the shell's pins, `[{kind, key, label, at}]` in their order: now, when
 * the tab has heard them, and at every change from the push topic or an act. Gives the
 * function that ends it; call it in `disconnectedCallback`. Every caller of a tab shares
 * one subscription to `ui.pins`, open while at least one listens. It shows nothing. Throws
 * a TypeError when `fn` is no function.
 */
export function pins(fn: (pins: Pin[]) => void): () => void {
  if (typeof fn !== "function") throw new TypeError("pins takes a function");
  const caller = { fn };
  pinsCallers.add(caller);
  if (pinsStop === null) openPins();
  else if (pinsText !== null) fn(pinsHeld.map((item) => ({ ...item })));
  return () => {
    if (pinsCallers.delete(caller)) closePins();
  };
}

/** The shell's pins with the file's state, `{pins, state, aside}`, as `/m/ui/api/pins`
 * gives them. */
interface PinsValue {
  pins: Pin[];
  state: "ok" | "unreadable" | "aside" | "unavailable";
  aside: string | null;
}

function pinsValueOf(list: Pin[], value: unknown): PinsValue {
  const record = (typeof value === "object" && value !== null ? value : {}) as Record<string, unknown>;
  const state = record.state === "unreadable" || record.state === "aside" || record.state === "unavailable"
    ? record.state : "ok";
  return { pins: list, state, aside: typeof record.aside === "string" ? record.aside : null };
}

function copyPinsValue(value: PinsValue): PinsValue {
  return { ...value, pins: value.pins.map((item) => ({ ...item })) };
}

/** Opens the tab's one subscription to `ui.pins`. */
function openPins(): void {
  // Held before the subscription opens, so a value it gives at once is taken.
  pinsStop = () => {};
  pinsStop = subscribe("ui", "pins", (value) => {
    pinsPushRevision += 1;
    takePins(value);
  });
}

/** Ends the subscription once no caller of `pins` or `pinsValue` listens. */
function closePins(): void {
  if (pinsCallers.size > 0 || pinsWholeCallers.size > 0 || pinsStop === null) return;
  pinsStop();
  pinsStop = null;
  pinsText = null;
  pinsHeld = [];
  pinsWholeText = null;
  pinsWholeHeld = null;
}

/** As `pins`, with the whole value: calls `fn` with `{pins, state, aside}` now, when the
 * tab has heard it, and at every change, on the subscription `pins` shares. For the
 * shell's Pinned section. */
function pinsValue(fn: (value: PinsValue) => void): () => void {
  const caller = { fn };
  pinsWholeCallers.add(caller);
  if (pinsStop === null) openPins();
  else if (pinsWholeHeld !== null) fn(copyPinsValue(pinsWholeHeld));
  return () => {
    if (pinsWholeCallers.delete(caller)) closePins();
  };
}

async function pinAct(body: Record<string, string>): Promise<PinAnswer> {
  const revision = pinsPushRevision;
  const answer = await api("ui", "api/pin", body);
  if (answer.status !== 200) return { ok: false, text: refusalText(answer.status, answer.data) };
  // A push heard while the act was out may already give a later state.
  if (revision === pinsPushRevision) takePins(answer.data);
  return { ok: true, text: "" };
}

/**
 * Pins the thing of `kind` and `key` under `label`, at the end of the shell's pins; one
 * pinned already keeps its place and takes `label`. Labels over 200 characters end with
 * an ellipsis in place of the 200th character. Any kind is kept. Resolves with
 * `{ok, text}`. If the result is unknown, `text` asks you to check the pin before trying
 * again, as in `No answer from the shell. Look whether it is pinned before you try again.`
 * A refusal gives its words in `text`. Callers of `pins` hear the act's list if no push
 * came in while the request was out. It shows nothing. Throws a TypeError for an argument
 * that is not a string, or is blank.
 */
export async function pin(kind: string, key: string, label: string): Promise<PinAnswer> {
  wordArgument("pin", "kind", kind);
  wordArgument("pin", "key", key);
  wordArgument("pin", "label", label);
  return await pinAct({ act: "add", kind, key, label: pinLabel(label) });
}

/** Unpins the thing of `kind` and `key`; one that is not pinned is no error. Resolves and
 * throws as `pin` does. */
export async function unpin(kind: string, key: string): Promise<PinAnswer> {
  wordArgument("unpin", "kind", kind);
  wordArgument("unpin", "key", key);
  return await pinAct({ act: "remove", kind, key });
}

/** Moves the pin of `kind` and `key` before the pin `before` names, or to the end for
 * null. When either is gone nothing changes. Resolves as `pin` does, and the list takes
 * the act's answer only if no push came in while it was out. For the shell's Pinned
 * section. */
async function movePin(kind: string, key: string, before: { kind: string; key: string } | null): Promise<PinAnswer> {
  const body: Record<string, string> = { act: "move", kind, key };
  if (before !== null) {
    body.before_kind = before.kind;
    body.before_key = before.key;
  }
  return await pinAct(body);
}

// --- start ------------------------------------------------------------------------------

defineForm(installed);
defineConfirm();
defineRow();
defineRail();
defineFrame();
defineMarkdown();
defineTabs();
defineMeter();
defineHarness();
defineIcon();
defineEmpty();
defineNotice();
defineSpark();
definePopover();
defineSwitch();
defineToggle();
definePin({
  gateway,
  announced: (kind) => pinKinds(view.modules).some((item) => item.kind === kind),
  onModules: (fn) => {
    watchers.add(fn);
    return () => { watchers.delete(fn); };
  },
  pins,
  pin,
  unpin,
  toast,
});
if (here.gateway) await startWorker();
push.start();
// `Back into the page` in a pop-out this window opened shows that route here.
addEventListener("message", (event) => {
  if (event.origin !== location.origin) return;
  const back = readBackInto(event.data);
  if (back !== null) navigate(back.module, back.route);
});
addEventListener("storage", (event) => {
  // A sign-in in another tab of this browser stores a new key.
  if (event.key === KEY_STORAGE && event.newValue) {
    setSignedOut(false);
    push.reset();
  }
});
// Read the modules once before any component runs, so `installed` and `components`
// answer from the first call; the topic keeps them current. A read that got no answer is
// tried once more: Firefox drops a fetch sent to a worker as it is replaced, and without
// the list the shell would say the page's own module is not installed.
{
  let first = await api("ui", "api/modules");
  if (first.status === 0) first = await api("ui", "api/modules");
  if (first.status === 200) take(first.data);
  push.hub.add("ui.modules", take);
}

if (document.getElementById("moxi-shell") !== null) {
  boot({
    gateway: here.gateway,
    acts: here.acts,
    installed,
    place: (host, module, name, attrs = {}, made = () => {}) => placeMade(host, module, name, attrs, made),
    modules: () => view.modules.filter((item) => item.state === "present").map((item) => ({
      name: item.name,
      page: components(item.name).find((comp) => comp.name === "page") ?? null,
      refused: item.refused.find((comp) => comp.name === "page")?.reason ?? null,
      hasPhonePage: item.has_phone_page === true,
      hasPhoneActs: item.has_phone_acts === true,
    })),
    known: (module) => row(module) !== undefined,
    blocks: () => panelBlocks(view.modules),
    pinKinds: () => pinKinds(view.modules),
    pinsValue,
    pin,
    unpin,
    move: movePin,
    toast,
    clock: (dueMs) => new WaitClock(dueMs),
    onModules: (fn) => watchers.add(fn),
    onSession: (fn) => {
      sessionWatchers.add(fn);
      if (signedOut) fn(false);
    },
    onState: (fn) => push.hub.onState(fn),
    state: (module) => push.hub.state(module),
    setNavigator: (fn) => { showPanel = fn; },
    setPhoneLine: (fn) => { takeLine = fn; },
    gate,
    signOut: async () => {
      const value = key();
      if (!value) {
        markSignedOut();
        return 403;
      }
      const answer = await fetched("/api/signout", { method: "POST", credentials: "same-origin", cache: "no-store",
                                                     headers: { "X-Moxi-Key": value, Accept: "application/json",
                                                                "Content-Type": "application/json" },
                                                     body: "{}" });
      return answer.status;
    },
    phoneName: async () => {
      const value = key();
      if (!value) return null;
      const answer = await fetched("/gw/phone", { headers: { "X-Moxi-Key": value, Accept: "application/json" },
                                                  credentials: "same-origin", cache: "no-store" });
      return phoneNameOf(answer.status, answer.data);
    },
    review: async () => {
      const answer = await api("ui", "api/settings/review");
      return reviewOf(answer.status, answer.data);
    },
  });
}
