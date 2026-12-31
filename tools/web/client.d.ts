// The types of the UI module's shared script, /m/ui/client.js, which every page imports
// by that absolute URL and every build leaves external. tools/web/tsconfig.base.json maps
// the URL to this file. Written by `npm run build` from packages/ui/web/src/client.ts;
// edit that file, not this one.

/** The component contract version this script speaks. */
export declare const CONTRACT: number;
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
export declare const panels: Panels;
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
export type ConfirmOutcome = {
    outcome: "accepted";
    status: string;
} | {
    outcome: "refused";
    code: number;
    text: string;
} | {
    outcome: "unknown";
    text: string;
} | {
    outcome: "cancelled";
} | {
    outcome: "desk";
    text: string;
};
/** How a sheet's line is marked: a line a change adds, a line it removes, or a line it
 * leaves as it is, shown among them. */
export type LineMark = "added" | "removed" | "same";
/** One line of a confirm sheet: a paragraph, or a marked line of a change. */
export type SheetLine = string | {
    text: string;
    mark: LineMark;
};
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
    clock(at: TimeAt, options?: {
        showSeconds?: boolean;
    }): string;
    near(at: TimeAt, options?: {
        now?: TimeAt;
        showSeconds?: boolean;
        sayToday?: boolean;
        words?: boolean;
    }): string;
    moment(at: TimeAt, options?: {
        showSeconds?: boolean;
    }): string;
    day(at: TimeAt): string;
    date(at: TimeAt, options?: {
        now?: TimeAt;
        words?: boolean;
    }): string;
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
export interface RowElement extends HTMLElement {
}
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
export interface RailElement extends HTMLElement {
}
/** `<moxi-ui-mark>`, one cell of `<moxi-ui-rail>`; its attributes are listed there. Its
 * `focus()` focuses its marker. With the flag `plain` it stands alone, in a row's state
 * cell before the state word: its state's shape, inline in an 11 px box, no button, line,
 * word or count, hidden from assistive tech. */
export interface MarkElement extends HTMLElement {
}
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
export interface TabsElement extends HTMLElement {
}
/** `<moxi-ui-tab>`, one tab of `<moxi-ui-tabs>`; its attributes are listed there. Its
 * `focus()` focuses the tab. */
export interface TabElement extends HTMLElement {
}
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
export interface MeterElement extends HTMLElement {
}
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
export interface HarnessElement extends HTMLElement {
}
/**
 * `<moxi-ui-spark>`, a sparkline, defined by this script: `values`, numbers separated by
 * commas or spaces, drawn evenly from left to right with a dot on the last. An entry that
 * is not a number is a gap in the line. `min` and `max` fix the scale, else it is the
 * values' own; a value past either is held to it. `label` names it as an image; without
 * one it is hidden from assistive tech. It is `--moxi-spark-width` (70px) by
 * `--moxi-spark-height` (18px).
 */
export interface SparkElement extends HTMLElement {
}
/**
 * `<moxi-ui-icon>`, one small line glyph, defined by this script. `name` is one of
 * `ICON_NAMES`, or `chevron`, the arrow of a disclosure, which points down and is turned
 * by whoever places it. It is drawn on a 16 px grid in a 1.6 px stroke of `currentColor`,
 * `--moxi-icon-size` (16px) square, and is always hidden from assistive tech: an icon
 * never carries a meaning alone, so the word beside it says it. A name it doesn't know
 * draws nothing and takes no room.
 */
export interface IconElement extends HTMLElement {
}
/** The names of `<moxi-ui-icon>`'s set, in the order the kit page shows them. */
export declare const ICON_NAMES: readonly string[];
/**
 * `<moxi-ui-empty>`, what a section with nothing in it draws, defined by this script: one
 * box on `--moxi-bg-sunken`, the `icon` (a name of `ICON_NAMES`) in a 40 px ring, the bold
 * `line` saying what is empty, the dim `detail` saying what shows here and when, and the
 * page's act in the `act` slot, drawn only when the page puts one there. For empty data
 * only: a missing module or fact draws nothing.
 */
export interface EmptyElement extends HTMLElement {
}
/**
 * `<moxi-ui-notice>`, one framed notice, defined by this script. `kind` is `failure` (the
 * problem icon in `--moxi-state-failed`) or `waiting` (the amber diamond); the box is
 * neutral and only that mark takes a colour. Then the bold `summary` and the dim `cause`.
 * What the page puts in the `detail` slot is folded behind a button reading `more`
 * ("Show the detail" when unset; "Show" becomes "Hide" while unfolded), beside a Copy
 * button that copies the detail's text, each child of a slotted element a line.
 */
export interface NoticeElement extends HTMLElement {
}
/**
 * The kit's stylesheet, for a page to add to its own shadow root (first in a Lit page's
 * `static styles`): the page's column, header and toolbar, sections and their box, the
 * table frame, its label row and group rows, chips, buttons, tiles and links, each a class
 * starting `moxi-`. It draws only with the theme's tokens. On the stacked card at 720 px
 * and under, a cell's `data-label` is shown before its content: the page sets it, the row
 * knows nothing of it.
 */
export declare const kitStyles: CSSStyleSheet;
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
export interface SwitchElement extends HTMLElement {
}
/** `<moxi-ui-segment>`, one choice of `<moxi-ui-switch>`; its `value` is listed there. */
export interface SegmentElement extends HTMLElement {
}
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
export interface ToggleElement extends HTMLElement {
}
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
/** Whether this page came through the gateway, on the phone. A component hides there what
 * the phone can't reach, such as a desk-only act. */
export declare function gateway(): boolean;
/** Whether the phone runs confirmed acts here: true on the gateway only while the shell
 * mounts them, as it stood when the page loaded. Where it is false a component may label
 * an act "at the desk"; `confirm` then shows where to do it. */
export declare function gatewayActs(): boolean;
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
export declare function phoneLine(page: Element, text: string | null): void;
/** Whether `module` is installed and present. */
export declare function installed(module: string): boolean;
/** The components `module` declares that the shell can place; empty when it is not
 * installed. */
export declare function components(module: string): ComponentInfo[];
/**
 * A request to `module`'s page, `path` relative to `/m/<module>/` (`"api/items?x=1"`).
 * With `body` it is a POST of that object as JSON; without, a GET. It sends the session
 * key, never retries, and never throws for an answer: a refusal is its status, and a
 * network failure is status 0. It throws a TypeError for a path that leaves
 * `/m/<module>/`, a body that is not an object, or a confirmed act's path, which only
 * `confirm` sends, after the user confirms it.
 */
export declare function api(module: string, path: string, body?: object): Promise<ApiResult>;
/**
 * Sends `file` whole as the body of `module`'s upload route at `path` (relative to
 * `/m/<module>/`, its query included: `"api/files?n=1"`), with the session key and
 * `Content-Type: application/octet-stream`, which an upload route asks for. `onProgress`
 * hears the bytes sent so far and the body's size as it goes. Like `api`, it never retries
 * and never throws for an answer: it resolves with the status and the answer's JSON, and
 * a network failure is status 0. It throws a TypeError for a path that leaves
 * `/m/<module>/`.
 */
export declare function upload(module: string, path: string, file: Blob, onProgress?: (sent: number, total: number) => void): Promise<ApiResult>;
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
export declare function confirm(module: string, path: string, body: object, sheet?: readonly string[]): Promise<ConfirmOutcome>;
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
export type RunOutcome<T> = {
    outcome: "done";
    value: T;
} | {
    outcome: "cancelled";
} | {
    outcome: "desk";
    text: string;
};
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
export declare function confirmRun<T>(sheet: RunSheet, run: () => Promise<T>): Promise<RunOutcome<T>>;
/**
 * Calls `fn` with each value of `module`'s topic `topic`: first its current value, then
 * each value that replaces it. Returns the function that ends the subscription; call it
 * in `disconnectedCallback`.
 */
export declare function subscribe(module: string, topic: string, fn: (data: any) => void): () => void;
/**
 * Runs `read` after `ms` milliseconds: a read the page has decided on but waits to send,
 * such as a list read again a while after a topic value, or a field's value read once
 * typing stops. The page root's mark counts it from now until a turn after what `read`
 * gives (its promise) has settled, so a press waits through the wait as well as the read.
 * Gives the function that cancels it: before `read` has run, `read` never runs and the
 * mark lets it go; after, it does nothing. Call it where the page would `clearTimeout`,
 * and in `disconnectedCallback`.
 */
export declare function readLater(read: () => unknown, ms: number): () => void;
/**
 * Places `module`'s component `name` at the end of `host`, with `attrs` as its HTML
 * attributes, once its script has defined it. Gives the element, or null when the
 * module is not installed, does not declare the component, asks for a contract this
 * shell does not place, or its script fails to load or to define the element. Throws a
 * TypeError for an attribute the component does not declare, a value not of its type,
 * or a required one left out. A page also takes `route`, its part of the URL after
 * `/m/<module>/`, which the shell gives it.
 */
export declare function place(host: Element, module: string, name: string, attrs?: Record<string, string>): Promise<Element | null>;
/** Shows `module`'s panel at `route` (relative to `/m/<module>/`) in the shell's one
 * document, with a new history entry; in the window form, a route of the page shown
 * stays in that form. While a page holds (`holdLeave`), it asks that page
 * first and moves only when the page says go. */
export declare function navigate(module: string, route?: string): void;
/**
 * Whether the page is shown in the shell's window form, which a pop-out opens at
 * `/w/<module>/<route>`: the page alone under one line naming it and the item it reads,
 * with `Back into the page`. The page shows the route as it would at `/m/<module>/`; in
 * the window form `navigate` within the page and `setAddress` keep the form. A page
 * hides its pop-out there.
 */
export declare function inWindow(): boolean;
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
export declare function listKeys(on: ListKeyHandlers): ListKeys;
/**
 * Shows a toast at the window's bottom left saying `text` (each run between backticks
 * drawn as code), with `action` when given: one button with the action's words, which
 * runs its `run` once and takes the toast away. Toasts stack upward, the newest at the
 * bottom, at most three; a fourth sends the oldest away. Each leaves on its own timer,
 * six seconds from when it shows, and stays while the pointer is over it or the focus is
 * in it. A page may raise one at any time, not only after the user's own act. Gives the
 * toast's handle. Throws a TypeError for empty text or an action without words or `run`.
 */
export declare function toast(text: string, action?: ToastAction): ToastHandle;
/**
 * Opens `module`'s `route` (relative to `/m/<module>/`) in its own window, in the shell's
 * window form, and gives that window, or null when the browser opened none. Popping out
 * the same route again comes back to its window. On the phone, through the gateway, it
 * opens nothing and gives null: the pop-out is the desk's. Throws a TypeError for a
 * route that leaves `/m/<module>/`.
 */
export declare function popOut(module: string, route?: string): Window | null;
/**
 * Holds the page shown in place while it has changes not saved. Every move off it (a link
 * in the shell, `navigate`, Back and Forward) then calls `ask(go)` and does nothing else;
 * the page asks in its own words and calls `go()` to leave, which releases the hold and
 * makes the move. The shell's own redraw on a modules or session event waits for the
 * release, and a load of another document gets the browser's own prompt. One page holds
 * at a time. Gives the function that releases the hold: call it when no change is left
 * and in `disconnectedCallback`.
 */
export declare function holdLeave(ask: (go: () => void) => void): () => void;
/**
 * Writes the page's own address, `route` relative to `/m/<module>/` (`/w/<module>/` in
 * the window form), in place of the current history entry, keeping its state, so Back
 * leaves the page. The shell takes the
 * page as still the one placed: it neither draws it again nor asks it. Throws a TypeError
 * for a module whose panel is not the one shown, or a route that leaves `/m/<module>/`.
 */
export declare function setAddress(module: string, route?: string): void;
/** Sets the shell document's theme mode and, when `name` is given, its theme, until the
 * document is next loaded, when the shell sets both from the `ui` settings `theme.mode`
 * and `theme.palette`. A name theme.css has no block for shows the default theme. For the
 * settings view, after it writes either setting. */
export declare function setTheme(mode: ThemeMode, name?: string): void;
/** The forms in the zone and clock the shell's document was served with (its root's
 * `data-time-zone` and `data-clock`, read at each call), so a page shows every time by the
 * core's time settings. With neither on the root, the browser's own zone and clock. */
export declare const times: Times;
/** The forms in a zone and clock given, for a model's test: `timesFor({zone:
 * "Asia/Kolkata", clock: "12-hour"})`. A zone the browser's `Intl` doesn't know is the
 * browser's own zone. */
export declare function timesFor(settings?: TimeSettings): Times;
/** A length of time, the same in every zone and clock: `lengthS` seconds, or with
 * `lengthS` null the time from `span.start` to `span.end`, cut down to the unit shown:
 * `0m` for zero or less, `<1m`, `14m`, `3h 05m` (or `3h`), `13h`, `2d 4h` (or `2d`),
 * `12d`. A length or a moment that is no time comes back as given. */
export declare function duration(lengthS: number | null, span?: TimeSpan): string;
/**
 * How long a page has waited since it was connected, for a line it shows only after a
 * while (`Reading…` once its first read has been out 400 ms). `start(onDue)`, from
 * `connectedCallback`, notes the time and arms a timer that calls `onDue` after `dueMs`;
 * `waitedMs()`, from `render`, is the time since on the monotonic clock
 * (`performance.now()`), and never less than `dueMs` once that timer has fired, so the
 * render the timer asks for always finds the wait due; `stop()`, from
 * `disconnectedCallback`, clears the timer.
 */
export declare class WaitClock {
    #private;
    readonly dueMs: number;
    constructor(dueMs: number);
    start(onDue: () => void): void;
    stop(): void;
    waitedMs(): number;
}
/**
 * Calls `fn` with the shell's pins, `[{kind, key, label, at}]` in their order: now, when
 * the tab has heard them, and at every change from the push topic or an act. Gives the
 * function that ends it; call it in `disconnectedCallback`. Every caller of a tab shares
 * one subscription to `ui.pins`, open while at least one listens. It shows nothing. Throws
 * a TypeError when `fn` is no function.
 */
export declare function pins(fn: (pins: Pin[]) => void): () => void;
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
export declare function pin(kind: string, key: string, label: string): Promise<PinAnswer>;
/** Unpins the thing of `kind` and `key`; one that is not pinned is no error. Resolves and
 * throws as `pin` does. */
export declare function unpin(kind: string, key: string): Promise<PinAnswer>;
