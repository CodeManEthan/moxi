// <moxi-ui-settings route="settings…">: the Settings page at the desk, placed by
// <moxi-ui-page> on its settings routes, in the shared kit's page frame (`kitStyles`).
//
// The header: the title, Settings, and one summary line: how many modules are listed,
// how many settings differ from their defaults once every section is in, and that they
// are read and written through `moxi config`, each number in bold. Under it the toolbar,
// the find field alone (36 px, at most 560 px, with the find icon); 24 px apart.
//
// Two columns, 220 px and the rest, 32 px apart: the list of modules with settings (from
// the read's `listed`), held 16 px from the window's top as the page scrolls, in two
// groups, `Core and shell` (the core and ui) and `Modules` (the rest, A to Z), each name
// with a chip counting its changed settings once its section is in, and `All changed`
// with its chip at the foot; and the pane, one module's settings at a time. The pane's
// head names the module, how many of its settings are changed, and the file they are
// kept in. Its rows are one box: each row its text at the left (the label at 600 with its
// key, its line, then its default and Reset where it is changed) and 340 px for its
// control at the right; a changed row has a 3 px edge in the text colour. The keys marked
// `common` come first and the rest behind `More`, the box's foot, under their sub-heads,
// heading rows of the box. The rows, counts and words come from `settings-model.ts`; the
// addresses from `find-model.ts`.
//
// A table a module keeps in a file of its own (`table_title` on its keys) is a section of
// its own after the module's rows and their `More`, never behind it: its title and line
// over its own box, its rows under their sub-heads, and the pane's foot names its file. A
// table whose file can't be read shows its error and fix and no row. When the module's own
// config file can't be read, the pane says so in a failure notice and the tables' boxes
// stay editable.
//
// ui's pane ends, after its More, with the Phone group, a section of its own, while the
// gateway is installed (`GET /api/gateway/state`, read with ui's section and every 30 s
// while ui is shown): `Phone access` as a word with where phones reach it, `Phone port`,
// then the phones (`<moxi-ui-phones>`). Its `gateway.*` keys count, match in Find and
// show in the changed view only while the group shows.
//
// Typed in, the find field's results take the columns' place: every drawn key of every
// listed module that matches, a section per module with `<matches> of <count>`, four rows
// a module until `Show them`, the matched words underlined, each row editable there.
// `All changed` opens the changed view, laid out the same way with every changed key. A
// module holding a change has its own Save line there.
//
// A module's pane opens with its install choices (`install` on its keys), under their
// sub-head, in schema order, and its other rows leave them out. An answered choice is its
// question over the key's own row, changed through Save like any key. A settled choice is
// just the row. A choice still open shows its question, On and Off with the suggested
// answer selected, and Confirm, which runs
// `moxi config answer` (`POST /api/settings/answer`) at once and reads the module again;
// the page writes nothing for a choice until Confirm. An answer that can hurt asks first,
// in the Save line's place, with the confirm Save shows for the same change, and Go back
// writes nothing. After an answer or a save the page sends `REVIEW_EVENT`, so the shell's
// line counts again.
//
// Nothing is written until Save. A change is held per module (`save-model.ts`): its row
// is heavier and says what it was, with Undo; `Reset` holds the default the same way.
// The Save line, a box held at the window's foot under the pane, with Save the page's
// one primary button, sends the shown module's changes and nothing else
// (`POST /api/settings/save`), says what each answer was, and turns into a confirm when
// a change can hurt. While any change is held the page holds the shell (`holdLeave`), so
// nothing leaves it without asking in the Save line's place.
//
// The page reads the shown module first (`GET /api/settings?module=`), draws the list
// from `listed`, then reads every other listed module four at a time, and reads them all
// again when its tab shows again, keeping the changes held. It writes its own address
// through `setAddress` as a module or `More` opens. When the shell draws the panel again
// in place (a modules or session event), the new element takes over what the old one
// held, the changes and the Save line's words among it, so nothing is lost.

import { css, html, LitElement, nothing } from "lit";
import type { PropertyValues } from "lit";
import { live } from "lit/directives/live.js";
import { ref } from "lit/directives/ref.js";
import { api, components, holdLeave, installed, kitStyles, setAddress, setTheme, times } from "/m/ui/client.js";
import type { SwitchChange, ThemeMode, ToggleChange } from "/m/ui/client.js";

import { accessLine, PHONE_HEAD, REREAD_MS, stateFailed, stateOf } from "./phone-model.ts";
import { REVIEW_EVENT } from "./review-model.ts";
import type { GatewayState } from "./phone-model.ts";
import "./phones.ts";
import { addressOf, changedView, find, FIND_HELP, FIND_READS, hits, parseAddress } from "./find-model.ts";
import type { Address, Group } from "./find-model.ts";
import {
  allSaved, answerConfirmOf, answerWords, changeLabel, clockOf, confirmOf, heldWords, leaveAsk, numberValue, Pending, same, saved,
  shownKey, staysWarned, transportWords,
} from "./save-model.ts";
import type { Confirm, SaveResult } from "./save-model.ts";
import { checkedClock, checkedZone } from "./times.ts";
import {
  answerFailed, blocksOf, changedCount, changedEdge, CORE, defaultOf, drawnKeys, INSTALL_HEAD, INSTALL_LINE, installChoices,
  isInstall, isPhoneKey, listEntries, listGroups, LOCKED, moduleOrder, moreWords, NOTHING_HERE, ownKeys, paneKeys, paneState,
  PATH_HINT, PHONE_MODULE, questionWords, READING, READING_AFTER_MS, readFailed, readKeys, readonlyKey, rowOf,
  settingsSummary, splitMore, tableFileWords, tablesOf, totalChanged, unansweredWords, unreadableWords, valueOf,
} from "./settings-model.ts";
import type { Control, Install, Row, Section, Setting, Toggle } from "./settings-model.ts";

const TAG = "moxi-ui-settings";
/** How many module reads run at once: each is a `moxi config` child, slow to start on
 * Windows, and past four more at once read no faster there. */
const READS_AT_ONCE = 4;
/** How long `Copied` shows after a key or command is copied. */
const COPIED_MS = 2000;
/** ui's keys the shell document's colours follow, applied at once when a save writes one. */
const THEME_KEYS = ["theme.mode", "theme.palette"];
/** ui's key that turns the side panels' keys on or off, set on the root at once when a
 * save writes it. */
const PANEL_KEYS = "panels.keys";
/** The core's keys that decide the zone and clock every page shows times in. */
const TIME_KEYS = ["time.zone", "time.clock"];
const MODES: readonly string[] = ["system", "light", "dark"];

/** What the page holds, and what a page placed again in its place takes over. */
interface Held {
  /** The read's listed modules, null until the first answer. */
  listed: string[] | null;
  sections: Map<string, Section>;
  /** The read's own error: the module snapshot is not ready or is off. */
  error: string | null;
  /** The address shown, null until the first answer. */
  address: Address | null;
  /** The changes not saved, per module, and the words a save or a read left beside rows. */
  pending: Pending;
  /** The Save line's words after a save's answer, per module, until the module's next change. */
  said: Map<string, string>;
  /** What is typed in the find field; Find's results show while it holds more than spaces. */
  query: string;
  /** The modules whose every match Find shows (`Show them` pressed). */
  showAll: Set<string>;
  /** The gateway's state, read with ui's section; null until read, or when the read failed. */
  gateway: GatewayState | null;
  /** Why the gateway's state can't be read, when its last read failed. */
  gatewayError: string | null;
}

function fresh(): Held {
  return { listed: null, sections: new Map(), error: null, address: null, pending: new Pending(), said: new Map(),
           query: "", showAll: new Set(), gateway: null, gatewayError: null };
}

/** What the page held when the shell took it out with the address unchanged: the shell is
 * drawing it again in place, and the element it places next takes this over. */
let carried: { path: string; held: Held } | null = null;

const STYLES = css`
  :host { display: block; min-width: 0; font-size: var(--moxi-font-size); }
  * { box-sizing: border-box; }
  /* The shell's panel already gives the page its sides and its top. */
  .moxi-page { padding: 0; }
  p { margin: 0; overflow-wrap: anywhere; }
  code { font-family: var(--moxi-font-mono); }
  button { font: inherit; color: inherit; }
  :focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: 2px; }
  .dim { color: var(--moxi-text-dim); }
  .link { padding: 0; border: 0; background: none; color: var(--moxi-text); cursor: pointer; }
  .link.dim { color: var(--moxi-text-dim); }
  .moxi-summary code { font-size: 13px; color: var(--moxi-text-dim); }
  .moxi-button[aria-expanded="true"] moxi-ui-icon[name="chevron"] { transform: rotate(180deg); }
  .moxi-button:disabled { opacity: 0.6; cursor: not-allowed; }
  .moxi-button.wn { border-color: var(--moxi-danger); color: var(--moxi-danger); }
  /* The find field: 36 px, at most 560 px, the find icon before it. */
  .find { display: flex; align-items: center; gap: 8px; box-sizing: border-box; width: 100%; max-width: 560px;
          height: 36px; padding: 0 12px; border: 1px solid var(--moxi-border-strong); border-radius: var(--moxi-radius);
          background: var(--moxi-bg-raised); color: var(--moxi-text-dim); }
  .find:focus-within { outline: 2px solid var(--moxi-accent); outline-offset: 1px; }
  .find input { flex: 1 1 auto; min-width: 0; height: auto; border: 0; padding: 0; background: none; font: inherit;
                color: var(--moxi-text); }
  .find input::placeholder { color: var(--moxi-text-dim); }
  .find input:focus-visible { outline: none; }
  .find .link { font-size: 14px; }
  /* The module list at the left, 220 px, and the pane, 32 px apart. */
  .cols { display: grid; grid-template-columns: 220px minmax(0, 1fr); column-gap: 32px; align-items: start; }
  .mods { position: sticky; top: 16px; align-self: start; min-width: 0; font-size: 14px; }
  .mods .glabel { margin: 0 0 4px; padding: 0 10px; color: var(--moxi-text-dim); font-size: var(--moxi-font-size-xs);
                  font-weight: 600; letter-spacing: 0.04em; line-height: 18px; text-transform: uppercase; }
  .mods .glabel + a { margin-top: 0; }
  .mods a + .glabel, .mods .under + .glabel { margin-top: 16px; }
  .mods a { display: flex; justify-content: space-between; align-items: center; gap: 6px; min-height: 32px;
            padding: 0 10px; border-radius: var(--moxi-radius); color: var(--moxi-text-dim); text-decoration: none;
            overflow-wrap: anywhere; }
  .mods a:hover { background: var(--moxi-bg-hover); }
  .mods a[aria-current] { background: var(--moxi-selected-soft); color: var(--moxi-text); font-weight: 600; }
  .mods a.u { color: var(--moxi-text); }
  .mods a .moxi-chip { flex: none; font-weight: 400; }
  .mods .under { display: block; padding: 0 10px; font-size: 12px; line-height: 16px; color: var(--moxi-text);
                 margin: -4px 0 6px; }
  .mods .total { margin-top: 12px; padding-top: 0; border-top: 0; font-size: 14px; position: relative; }
  .mods .total::before { content: ""; position: absolute; left: 0; right: 0; top: -7px; border-top: 1px solid var(--moxi-border); }
  .mods .error { font-size: 13px; line-height: 18px; color: var(--moxi-text-dim); margin-top: 10px; padding: 0 10px; }
  .pane { min-width: 0; }
  /* The pane's head: the module's name, how many are changed, and its file at the right. */
  .phead { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 12px; margin-bottom: 12px; }
  .phead h2 { margin: 0; font-size: var(--moxi-font-size-lg); font-weight: 600; line-height: 24px; overflow-wrap: anywhere; }
  .phead .file { margin-left: auto; color: var(--moxi-text-dim); font-size: 13px; line-height: 18px; overflow-wrap: anywhere;
                 min-width: 0; }
  .phead .file code { font-size: 12px; color: var(--moxi-text-dim); }
  /* A section of the pane (install choices, a module's table, ui's Phone group): its
     heading and its line over a box of its own. */
  .psec { margin-top: 24px; }
  .psec:first-child { margin-top: 0; }
  .sech { display: flex; flex-wrap: wrap; align-items: baseline; gap: 2px 12px; margin-bottom: 8px; }
  .sech h3 { margin: 0; font-size: 15px; font-weight: 600; line-height: 20px; color: var(--moxi-text); }
  .sech .tbll { color: var(--moxi-text-dim); font-size: 13px; line-height: 18px; flex-basis: 100%; }
  .psec + .rows, .rows + .psec, .notice + .rows, .notice + .psec, .psec + .notice { margin-top: 24px; }
  .rows + .rows { margin-top: 16px; }
  /* The rows of one box, a hairline between each two; a group's sub-head a heading row. */
  .rows > * + * { border-top: 1px solid var(--moxi-border); }
  .rows > :first-child { border-top-left-radius: calc(var(--moxi-radius-lg) - 1px);
                         border-top-right-radius: calc(var(--moxi-radius-lg) - 1px); }
  .rows > :last-child { border-bottom-left-radius: calc(var(--moxi-radius-lg) - 1px);
                        border-bottom-right-radius: calc(var(--moxi-radius-lg) - 1px); }
  .rows > .subh { display: flex; align-items: center; min-height: 34px; padding: 0 20px; background: var(--moxi-bg);
                  color: var(--moxi-text-dim); font-size: 13px; line-height: 18px; }
  /* A row: the text at the left, 340 px for its control at the right, 32 px apart. A
     control that needs the width goes under the text across the row. */
  .set { position: relative; display: grid; grid-template-columns: minmax(0, 1fr) 340px; column-gap: 32px;
         align-items: start; padding: 16px 20px; }
  .set > .l1 { display: contents; }
  .set > * { grid-column: 1; min-width: 0; }
  .set .lb { grid-column: 1; min-width: 0; overflow-wrap: anywhere; font-size: 15px; font-weight: 600; line-height: 22px; }
  /* The control's 36 px are centred on the label's first line, 22 px tall. */
  .set .ctl { grid-column: 2; grid-row: 1 / span 8; display: flex; flex-wrap: wrap; justify-content: flex-end;
              align-items: center; gap: 8px; min-width: 0; min-height: 36px; margin-top: -7px; }
  .set > .wide, .set > textarea, .set > .items, .set > .table, .set > .entries { grid-column: 1 / -1; }
  /* A setting that differs from its default: a 3 px edge in the text colour at the box's
     left side. */
  .set[data-changed]::before { content: ""; position: absolute; left: 0; top: 12px; bottom: 12px; width: 3px;
                               background: var(--moxi-text); }
  .key { font-family: var(--moxi-font-mono); font-size: 12px; font-weight: 400; line-height: 18px;
         color: var(--moxi-text-dim); margin-left: 10px; cursor: copy; }
  .key.own { font-size: 14px; line-height: 22px; color: var(--moxi-text); margin-left: 0; font-weight: 600; }
  .copied { font-size: 12px; font-weight: 400; margin-left: 8px; }
  .l2 { font-size: 14px; line-height: 20px; color: var(--moxi-text-dim); margin-top: 2px; overflow-wrap: anywhere; }
  .l2.dl { font-size: 13px; line-height: 18px; margin-top: 6px; }
  .l2 .said { display: block; min-width: 0; overflow-wrap: anywhere; }
  .l2 code { font-family: var(--moxi-font-mono); color: var(--moxi-text); font-size: 12px; overflow-wrap: anywhere; }
  .l2 .nt { display: inline; }
  .l2.prob { display: flex; align-items: flex-start; gap: 8px; color: var(--moxi-text); font-weight: 600; margin-top: 6px; }
  .l2.prob moxi-ui-icon { flex: none; margin-top: 2px; }
  .small { display: inline-flex; align-items: center; gap: 4px; height: 22px; padding: 0 6px; margin-left: 2px;
           border: 0; border-radius: var(--moxi-radius); background: none; color: var(--moxi-text-dim); cursor: pointer;
           font-size: 13px; }
  .small:hover:not(:disabled) { background: var(--moxi-bg-hover); color: var(--moxi-text); }
  /* Controls: 32 px for a button, 36 px for a field or a pick, 26 px inside a list. */
  .fld { box-sizing: border-box; height: 36px; border: 1px solid var(--moxi-border-strong); border-radius: var(--moxi-radius);
         padding: 0 10px; font: inherit; font-size: 14px; line-height: 20px; background: var(--moxi-bg-raised);
         color: var(--moxi-text); min-width: 0; }
  .fld.num { width: 96px; text-align: right; font-variant-numeric: tabular-nums; }
  .fld.txt { width: 100%; }
  .fld:disabled, button:disabled { opacity: 0.6; cursor: not-allowed; }
  .fld:focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: 1px; }
  select.fld { text-align: left; }
  .pick { position: relative; display: inline-flex; align-items: center; width: 100%; }
  .pick select.fld { width: 100%; appearance: none; padding: 0 28px 0 10px; cursor: pointer; }
  .pick .caret { position: absolute; right: 7px; font-size: 12px; line-height: 1; color: var(--moxi-text-dim);
                 pointer-events: none; }
  .unit { color: var(--moxi-text-dim); font-size: 13px; }
  .tri { display: inline-flex; flex-wrap: wrap; gap: 4px; font-size: 13px; line-height: 1; }
  .tri button { height: 32px; padding: 0 12px; border: 1px solid var(--moxi-border-strong); border-radius: var(--moxi-radius);
                background: var(--moxi-bg-raised); color: var(--moxi-text-dim); cursor: pointer; }
  .tri button[aria-checked="true"] { color: var(--moxi-text); font-weight: 600; border-color: var(--moxi-text); }
  .toks { display: inline-flex; flex-wrap: wrap; justify-content: flex-end; align-items: center; gap: 6px; font-size: 13px; }
  .tok { display: inline-flex; align-items: center; gap: 6px; height: 26px; padding: 0 4px 0 8px;
         border: 1px solid var(--moxi-border-strong); border-radius: var(--moxi-radius); background: var(--moxi-bg-raised);
         overflow-wrap: anywhere; }
  .tok .link { display: inline-flex; align-items: center; justify-content: center; width: 18px; height: 18px;
               color: var(--moxi-text-dim); font-size: 13px; line-height: 1; border-radius: 4px; }
  .tok .link:hover { background: var(--moxi-bg-hover); color: var(--moxi-text); }
  .ctl .link, .ctl .link.dim { min-height: 32px; padding: 0 12px; border: 1px solid var(--moxi-border-strong);
                               border-radius: var(--moxi-radius); background: var(--moxi-bg-raised); font-size: 13px; }
  .ctl .toks .link.dim { min-height: 26px; padding: 0 8px; }
  .ctl .tok .link { min-height: 0; padding: 0; border: 0; background: none; }
  .ctl > span.dim { font-size: 13px; }
  .ctl > span.dim .link { margin-left: 4px; }
  .wide { display: block; border: 1px solid var(--moxi-border); border-radius: var(--moxi-radius); padding: 6px 10px;
          font-size: 13px; line-height: 18px; margin-top: 10px; overflow-wrap: anywhere; background: var(--moxi-bg-sunken); }
  .entries { display: grid; gap: 0; margin-top: 10px; padding: 0 0 0 16px; }
  .entry { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; column-gap: 14px;
           font-size: 14px; line-height: 20px; min-height: 26px; padding: 6px 0; }
  .entries .entry + .entry { border-top: 1px solid var(--moxi-border); }
  .entry .l2 { flex-basis: 100%; margin-top: 0; font-size: 13px; line-height: 18px; }
  .entry .l2 .said { display: inline; }
  .entry .l2 .nt { margin-left: 8px; }
  .table { display: grid; column-gap: 8px; row-gap: 0; align-items: center; font-size: 13px; line-height: 18px;
           margin-top: 10px; }
  .table .trow { grid-column: 1 / -1; display: grid; grid-template-columns: subgrid; align-items: center;
                 padding: 4px 0; }
  .table .trow:not(:last-child) { border-bottom: 1px solid var(--moxi-border); }
  .table .h { color: var(--moxi-text-dim); overflow-wrap: anywhere; }
  .table .fld { height: 26px; font-size: 13px; padding: 0 8px; min-width: 0; width: 100%; }
  /* More, the box's foot: its words wrap beside Show, which keeps to their first line. */
  .more { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-start; column-gap: 14px; row-gap: 4px;
          padding: 10px 20px; background: var(--moxi-bg-sunken); font-size: 14px; line-height: 20px; color: var(--moxi-text-dim); }
  .rows > .more { border-top-color: var(--moxi-border-strong); }
  .more > span { flex: 1 1 0; min-width: 12em; }
  .more b { font-weight: 600; color: var(--moxi-text); margin-right: 10px; }
  .more > .moxi-button { margin: -3px 0; }
  .note { font-size: 14px; line-height: 20px; color: var(--moxi-text-dim); padding: 12px 0; }
  /* A failure notice: the neutral box, the problem icon in the failed state's colour, its
     words at 600, its fix as code with Copy, and Try again where it has one. */
  .notice { display: grid; grid-template-columns: auto minmax(0, 1fr); column-gap: 10px; padding: 12px 16px;
            border: 1px solid var(--moxi-border-strong); border-radius: var(--moxi-radius-lg);
            background: var(--moxi-bg-raised); font-size: 14px; line-height: 20px; }
  .notice > .mk { display: inline-flex; align-items: center; height: 20px; color: var(--moxi-state-failed); }
  .notice > .words { display: grid; gap: 6px; justify-items: start; min-width: 0; overflow-wrap: anywhere; }
  .notice .sum { font-weight: 600; }
  .notice .fix { color: var(--moxi-text-dim); font-size: 13px; }
  .notice code { color: var(--moxi-text); overflow-wrap: anywhere; }
  .notice + .notice { margin-top: 8px; }
  .foot { display: flex; flex-wrap: wrap; justify-content: space-between; column-gap: 18px; font-size: 13px;
          line-height: 18px; color: var(--moxi-text-dim); margin-top: 12px; padding: 0 2px 28px; }
  .foot .files { display: grid; min-width: 0; }
  .foot .file { overflow-wrap: anywhere; min-width: 0; }
  .foot a { color: var(--moxi-text); text-decoration: none; }
  .inst .ask { padding: 16px 20px; position: relative; }
  .ask .q { margin: 0; font-size: 14px; line-height: 20px; color: var(--moxi-text); overflow-wrap: anywhere; }
  .ask .set { position: static; padding: 10px 0 0; }
  .ask[data-settled] .set { padding-top: 0; }
  .ask .acts { display: inline-flex; align-items: center; column-gap: 10px; }
  .set.un .lb { font-weight: 600; }
  .set.un .fld { border-color: var(--moxi-text-dim); }
  .set.dg .lb, .l2 .w { color: var(--moxi-danger); }
  .set.dg .lb .key { color: var(--moxi-text-dim); }
  .l2 b { font-weight: 600; color: var(--moxi-text); }
  .l2 .w b { color: var(--moxi-danger); }
  .entry.un > span:first-child { font-weight: 600; }
  .fld.add { width: 140px; height: 26px; font-size: 13px; padding: 0 8px; text-align: left; }
  textarea.fld { display: block; width: 100%; height: auto; min-height: 5rem; margin-top: 10px; padding: 6px 10px;
                 font-family: var(--moxi-font-mono); font-size: 13px; line-height: 18px; resize: vertical; }
  .items { display: grid; gap: 4px; margin-top: 10px; }
  .items .item { display: flex; align-items: center; gap: 8px; }
  .items .item + .item { border-top: 1px solid var(--moxi-border); padding-top: 4px; }
  .items .fld { flex: 1 1 auto; height: 26px; min-width: 0; font-size: 13px; }
  /* The Save line: a box of its own 16 px under the rows, held at the window's foot over
     what scrolls under it. With nothing held it is drawn quietly. */
  .savebar { position: sticky; bottom: 0; z-index: 1; padding: 16px 0; background: var(--moxi-bg); }
  .save { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 8px 18px;
          padding: 12px 16px; border: 1px solid var(--moxi-border-strong); border-radius: var(--moxi-radius-lg);
          background: var(--moxi-bg-raised); font-size: 14px; line-height: 20px; color: var(--moxi-text-dim); }
  .save[data-state="rest"] { padding: 4px 16px; border-color: transparent; background: var(--moxi-bg); }
  .save.conf { align-items: flex-start; }
  .save .msg { flex: 1 1 240px; min-width: 0; overflow-wrap: anywhere; }
  .save .msg b { font-weight: 600; color: var(--moxi-text); }
  .save .msg b.w { color: var(--moxi-danger); }
  .save .msg span { display: block; }
  .save .btns { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; flex: none; }
  .missing { font-size: 13px; line-height: 18px; color: var(--moxi-text-dim); padding-bottom: 28px; }
  .resh { display: flex; flex-wrap: wrap; justify-content: space-between; column-gap: 18px; margin-bottom: 16px;
          padding: 0 2px; font-size: 13px; line-height: 18px; color: var(--moxi-text-dim); }
  .resh a { color: var(--moxi-text); text-decoration: none; }
  .res .moxi-section { margin-bottom: 24px; }
  .res .moxi-section-head h2 a { color: var(--moxi-text); text-decoration: none; }
  .res .moxi-section-head h2 a:hover { text-decoration: underline; }
  .res .savebar { padding-bottom: 0; }
  .morein { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 8px; padding: 10px 20px;
            background: var(--moxi-bg-sunken); font-size: 13px; line-height: 18px; color: var(--moxi-text-dim); }
  .rows > .morein { border-top-color: var(--moxi-border-strong); }
  .help { max-width: 440px; padding-top: 6px; font-size: 13px; line-height: 18px; }
  .aside { font-size: 13px; line-height: 18px; color: var(--moxi-text-dim); border-top: 1px solid var(--moxi-border);
           padding: 10px 2px 0; }
  .help ~ .aside { max-width: 440px; border-top: 0; padding: 8px 0 0; }
  .hit { color: var(--moxi-text); text-decoration: underline; text-decoration-color: var(--moxi-text-dim);
         text-underline-offset: 3px; }
  /* Where the text and the control don't fit side by side, the control goes under the
     text, at the row's full width. */
  @container (max-width: 659px) {
    .set { grid-template-columns: minmax(0, 1fr); }
    .set .ctl { grid-column: 1; grid-row: auto; order: 1; justify-content: flex-start; margin-top: 10px; }
    .set > .wide, .set > textarea, .set > .items, .set > .table, .set > .entries { order: 2; }
    .set .ctl .pick, .set .ctl .fld.txt { width: 100%; }
    .toks { justify-content: flex-start; }
  }
  @media (max-width: 720px) {
    .cols { grid-template-columns: minmax(0, 1fr); row-gap: 16px; }
    .mods { position: static; display: flex; flex-wrap: wrap; align-items: center; column-gap: 4px; row-gap: 2px;
            padding-bottom: 12px; border-bottom: 1px solid var(--moxi-border); }
    .mods .glabel { flex-basis: 100%; margin: 6px 0 2px; }
    .mods a + .glabel, .mods .under + .glabel { margin-top: 8px; }
    .mods .under { margin: 0 6px 0 -4px; padding: 0; align-self: center; }
    .mods .total { margin-top: 0; }
    .mods .total::before { content: none; }
    .mods .error { flex-basis: 100%; margin-top: 4px; }
    .set { padding: 14px 16px; }
    .rows > .subh, .more, .morein { padding-left: 16px; padding-right: 16px; }
  }
`;

/** The module an address names, read before the read says which modules are listed. */
function namedIn(route: string): string {
  const parts = route.replace(/^\/+|\/+$/g, "").split("/").filter(Boolean);
  return parts[0] === "settings" && parts[1] ? parts[1] : CORE;
}

export class UiSettings extends LitElement {
  static styles = [kitStyles, STYLES];

  static properties = {
    route: { type: String },
  };

  route = "settings";
  #held: Held = fresh();
  /** The read failed as a whole: its words, and Try again. */
  #failed: string | null = null;
  /** The pane says it is reading once a read has taken this long. */
  #slow = false;
  #slowTimer: ReturnType<typeof setTimeout> | null = null;
  /** The key or command whose `Copied` shows, and its timer. */
  #copied: string | null = null;
  #copiedTimer: ReturnType<typeof setTimeout> | null = null;
  /** The path the page is at, for telling a redraw in place from a move away. */
  #path = "";
  #reads = 0;
  /** The module whose save is running. */
  #saving: string | null = null;
  /** The module whose Save line asks to confirm a change that can hurt. */
  #confirm: string | null = null;
  /** The shell's move waiting on the leave ask, while it shows. */
  #leave: (() => void) | null = null;
  /** The move to make once a save asked for by `Save and leave` writes every change. */
  #leaving: (() => void) | null = null;
  /** The rows whose Edit is open, and the row whose Add field is, as `<module>/<key>`. */
  #editing = new Set<string>();
  #adding: string | null = null;
  /** What was typed in a number field or a table's cell, by `<module>/<key>` (and the
   * cell), shown while it reads as the value held, so the typing is not read back over. */
  #typed = new Map<string, string>();
  /** Releases the page's hold on the shell; null while it holds none. */
  #release: (() => void) | null = null;
  /** The answer picked for an unanswered install choice, by `<module>/<key>`, until Confirm;
   * a choice with none shows its suggestion. */
  #picks = new Map<string, boolean>();
  /** The choice whose answer is being written, as `<module>/<key>`. */
  #answering: string | null = null;
  /** The install choice whose Confirm waits on the Save line's confirm, while it shows. */
  #answerAsk: { module: string; key: string; on: boolean } | null = null;
  /** What an answer left beside its choice, by `<module>/<key>`, until its next answer. */
  #answerSaid = new Map<string, string>();
  /** Reads the gateway's state every 30 s while ui's settings are shown. */
  #stateTimer: ReturnType<typeof setInterval> | null = null;
  readonly #onVisible = (): void => {
    if (document.visibilityState === "visible" && this.#held.listed !== null) void this.#readAll();
  };

  connectedCallback(): void {
    super.connectedCallback();
    const route = (this.getAttribute("route") ?? this.route ?? "settings").replace(/^\/+|\/+$/g, "");
    this.route = route;
    this.#path = location.pathname;
    document.addEventListener("visibilitychange", this.#onVisible);
    this.#stateTimer = setInterval(() => {
      const at = this.#held.address;
      if (at?.view === "module" && at.module === PHONE_MODULE && this.#held.query.trim() === "") void this.#readState();
    }, REREAD_MS);
    const taken = carried !== null && carried.path === location.pathname ? carried.held : null;
    carried = null;
    if (taken !== null && taken.listed !== null) {
      // The address the old element showed, unless the route names another (the changed
      // view keeps the module it goes back to).
      const kept = taken.address !== null && addressOf(taken.address) === route ? taken.address : null;
      this.#held = { ...taken, address: kept ?? parseAddress(route, taken.listed) };
      this.#syncHold();
      void this.#readAll();
    } else {
      void this.#readFirst();
    }
  }

  disconnectedCallback(): void {
    super.disconnectedCallback();
    document.removeEventListener("visibilitychange", this.#onVisible);
    for (const timer of [this.#slowTimer, this.#copiedTimer]) if (timer !== null) clearTimeout(timer);
    if (this.#stateTimer !== null) clearInterval(this.#stateTimer);
    this.#stateTimer = null;
    const release = this.#release;
    this.#release = null;
    release?.();
    carried = location.pathname === this.#path ? { path: this.#path, held: this.#held } : null;
  }

  // --- reading ----------------------------------------------------------------------------

  /** The shown module first, then every other listed module. */
  async #readFirst(): Promise<void> {
    this.#failed = null;
    this.#startSlow();
    const shown = await this.#read(namedIn(this.route));
    if (!shown) return;
    const listed = this.#held.listed ?? [];
    this.#held.address = parseAddress(this.route, listed);
    this.requestUpdate();
    if (!this.#held.sections.has(this.#held.address.module) && !(await this.#read(this.#held.address.module))) return;
    await this.#readRest(moduleOrder(listed).filter((name) => !this.#held.sections.has(name)));
  }

  /** Every listed module again, the shown one first. */
  async #readAll(): Promise<void> {
    const shown = this.#held.address?.module ?? CORE;
    if (!(await this.#read(shown))) return;
    const listed = this.#held.listed ?? [];
    await this.#readRest(moduleOrder(listed).filter((name) => name !== shown));
  }

  async #readRest(names: string[]): Promise<void> {
    const queue = [...names];
    const worker = async (): Promise<void> => {
      for (let name = queue.shift(); name !== undefined; name = queue.shift()) {
        if (!(await this.#read(name))) return;
      }
    };
    await Promise.all(Array.from({ length: READS_AT_ONCE }, worker));
  }

  /** Reads one module's section, and with ui's the gateway's state; false when the read
   * failed as a whole. A change held for a key the read finds moved says so at once
   * (`Pending.refresh`). */
  async #read(module: string): Promise<boolean> {
    this.#reads += 1;
    const [answer] = await Promise.all([
      api("ui", `api/settings?module=${encodeURIComponent(module)}`),
      module === PHONE_MODULE ? this.#readState() : null,
    ]);
    this.#reads -= 1;
    const data = answer.data;
    if (answer.status !== 200 || !Array.isArray(data?.sections) || !Array.isArray(data?.listed)) {
      // A read after the page has its list keeps what it shows.
      if (this.#held.listed === null) this.#failed = readFailed(answer.status, data);
      this.requestUpdate();
      return false;
    }
    const listed: string[] = data.listed.filter((name: unknown): name is string => typeof name === "string");
    this.#held.listed = listed;
    this.#held.error = typeof data.error === "string" && data.error !== "" ? data.error : null;
    for (const section of data.sections as Section[]) {
      if (typeof section?.module !== "string") continue;
      this.#held.sections.set(section.module, section);
      if (Array.isArray(section.keys)) this.#held.pending.refresh(section.module, readKeys(section));
    }
    for (const name of [...this.#held.sections.keys()]) {
      if (!listed.includes(name)) this.#held.sections.delete(name);
    }
    this.#syncHold();
    this.requestUpdate();
    return true;
  }

  /** The gateway's state. A read that fails leaves the Phone group out and says why. */
  async #readState(): Promise<void> {
    const answer = await api("ui", "api/gateway/state");
    const state = answer.status === 200 ? stateOf(answer.data) : null;
    this.#held.gateway = state;
    this.#held.gatewayError = state === null ? stateFailed(answer.status, answer.data) : null;
    this.requestUpdate();
  }

  /** Whether the Phone group shows: the gateway is installed, as its state was last read. */
  #phone(): boolean {
    return this.#held.gateway?.installed === true;
  }

  #startSlow(): void {
    this.#slow = false;
    if (this.#slowTimer !== null) clearTimeout(this.#slowTimer);
    this.#slowTimer = setTimeout(() => {
      this.#slowTimer = null;
      this.#slow = true;
      this.requestUpdate();
    }, READING_AFTER_MS);
  }

  #retry(): void {
    this.#held = fresh();
    this.#syncHold();
    this.requestUpdate();
    void this.#readFirst();
  }

  // --- moving within the page ---------------------------------------------------------------

  /** Shows `address`, writing the page's own address for it. Opening anything ends a search. */
  #open(address: Address): void {
    this.#held.address = address;
    this.#held.query = "";
    this.#held.showAll.clear();
    this.#confirm = null;
    this.#answerAsk = null;
    try {
      setAddress("ui", addressOf(address));
      this.#path = location.pathname;
    } catch {
      // The panel shown is not ui's (the page placed by hand): the address stays.
    }
    this.requestUpdate();
  }

  #openModule(event: MouseEvent, module: string): void {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    this.#open({ view: "module", module, more: false, pair: false, missing: null });
  }

  /** `N changed`: the changed view, which goes back to the module shown. */
  #openChanged(event: MouseEvent): void {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    this.#open({ view: "changed", module: this.#held.address?.module ?? CORE, more: false, pair: false, missing: null });
  }

  #search(text: string): void {
    this.#held.query = text;
    this.#confirm = null;
    this.#answerAsk = null;
    this.requestUpdate();
  }

  /** `Clear`, or Escape in the field: the search ends and what it covered shows again. */
  #clear(): void {
    this.#held.query = "";
    this.#held.showAll.clear();
    this.requestUpdate();
    void this.updateComplete.then(() => (this.renderRoot.querySelector("[data-part=find] input") as HTMLInputElement | null)?.focus());
  }

  #toggleMore(): void {
    const at = this.#held.address;
    if (at !== null) this.#open({ ...at, more: !at.more, missing: null });
  }

  #copy(text: string): void {
    void navigator.clipboard?.writeText(text).catch(() => undefined);
    this.#copied = text;
    if (this.#copiedTimer !== null) clearTimeout(this.#copiedTimer);
    this.#copiedTimer = setTimeout(() => {
      this.#copiedTimer = null;
      this.#copied = null;
      this.requestUpdate();
    }, COPIED_MS);
    this.requestUpdate();
  }

  // --- changing and saving --------------------------------------------------------------------

  /** Takes the hold on the shell while any change is held, and releases it when none is. */
  #syncHold(): void {
    const held = this.#held.pending.total() > 0;
    if (held && this.#release === null) {
      this.#release = holdLeave((go) => this.#ask(go));
    } else if (!held && this.#release !== null) {
      const release = this.#release;
      this.#release = null;
      this.#leave = null;
      release();
    }
  }

  /** A change was made, undone or dropped in `module`: its Save line says what is held now. */
  #changed(module: string): void {
    this.#held.said.delete(module);
    if (this.#confirm === module) this.#confirm = null;
    if (this.#answerAsk?.module === module) this.#answerAsk = null;
    this.#syncHold();
    this.requestUpdate();
  }

  #edit(module: string, key: Setting, value: unknown): void {
    this.#held.pending.edit(module, key, value);
    this.#changed(module);
  }

  /** A table's TOML text: the text the read gave drops the change. */
  #editToml(module: string, key: Setting, text: string): void {
    if (text === (typeof key.value === "string" ? key.value : "")) this.#held.pending.undo(module, key.name);
    else this.#held.pending.edit(module, key, text);
    this.#changed(module);
  }

  /** The list `key` holds as shown: the held one, else the one read. */
  #items(module: string, key: Setting): unknown[] {
    const value = valueOf(shownKey(this.#held.pending, module, key));
    return Array.isArray(value) ? [...value] : [];
  }

  /** A list item typed for `key`: a number for a list of numbers when it reads as one. */
  #item(key: Setting, text: string): unknown {
    return key.items === "int" || key.items === "float" ? numberValue(text) : text;
  }

  #addItem(module: string, key: Setting, text: string): void {
    this.#adding = null;
    if (text.trim() === "") {
      this.requestUpdate();
      return;
    }
    this.#edit(module, key, [...this.#items(module, key), this.#item(key, text.trim())]);
  }

  #toggleEdit(at: string): void {
    if (this.#editing.has(at)) this.#editing.delete(at);
    else this.#editing.add(at);
    this.requestUpdate();
  }

  /** Saves `module`'s changes, after the confirm when one can hurt. Gives the answer's
   * results, or null when nothing was sent or no answer could be read. */
  async #save(module: string, confirmed = false): Promise<SaveResult[] | null> {
    const section = this.#held.sections.get(module);
    if (section === undefined || this.#saving !== null) return null;
    const keys = section.keys;
    const changes = this.#held.pending.changes(module, keys);
    if (changes.length === 0) return null;
    if (!confirmed && confirmOf(keys, changes) !== null) {
      this.#confirm = module;
      this.#answerAsk = null;
      this.requestUpdate();
      return null;
    }
    this.#confirm = null;
    this.#answerAsk = null;
    this.#saving = module;
    this.#held.said.delete(module);
    this.requestUpdate();
    const answer = await api("ui", "api/settings/save", this.#held.pending.body(module, keys));
    const data = answer.data;
    let results: SaveResult[] | null = null;
    let at = Date.now() / 1000;
    if (answer.status === 200 && Array.isArray(data?.results)) {
      results = data.results as SaveResult[];
      this.#held.pending.answer(module, keys, results);
      if (typeof data.saved_at === "number") at = data.saved_at;
      this.#held.said.set(module, answerWords(keys, results, clockOf(at, times)));
    } else {
      this.#held.said.set(module, transportWords(answer.status));
    }
    this.#saving = null;
    this.requestUpdate();
    // After any answer the module is read again; the hold is released once that is in.
    await this.#read(module);
    dispatchEvent(new CustomEvent(REVIEW_EVENT));
    if (module === "ui" && results?.some((result) => saved(result) && THEME_KEYS.includes(result.key))) {
      this.#applyTheme();
    }
    if (module === "ui" && results?.some((result) => saved(result) && result.key === PANEL_KEYS)) {
      this.#applyPanelKeys();
    }
    if (module === CORE && results?.some((result) => saved(result) && TIME_KEYS.includes(result.key))) {
      // The save line was worded before the root took the new zone and clock: word it again.
      if (await this.#applyTimes()) this.#held.said.set(module, answerWords(keys, results, clockOf(at, times)));
    }
    this.#syncHold();
    this.requestUpdate();
    return results;
  }

  /** Picks On or Off for an unanswered install choice; nothing is written until Confirm. */
  #pick(at: string, on: boolean): void {
    this.#picks.set(at, on);
    if (this.#answerAsk !== null && `${this.#answerAsk.module}/${this.#answerAsk.key}` === at) this.#answerAsk = null;
    this.requestUpdate();
  }

  /** Confirm on an unanswered install choice: when the answer can hurt, the Save line's
   * confirm first; then `moxi config answer` for it, the module read again and the shell
   * told to count again. */
  async #answer(module: string, key: string, on: boolean, confirmed = false): Promise<void> {
    if (this.#answering !== null) return;
    if (!confirmed && answerConfirmOf(this.#held.sections.get(module)?.keys ?? [], key, on) !== null) {
      this.#answerAsk = { module, key, on };
      this.#confirm = null;
      this.requestUpdate();
      void this.updateComplete.then(() => {
        this.renderRoot.querySelector("[data-part=save]")?.scrollIntoView({ block: "nearest" });
      });
      return;
    }
    this.#answerAsk = null;
    const at = `${module}/${key}`;
    this.#answering = at;
    this.#answerSaid.delete(at);
    this.requestUpdate();
    const answer = await api("ui", "api/settings/answer", { module, key, answer: on ? "on" : "off" });
    const data = answer.data;
    if (answer.status === 200) {
      this.#picks.delete(at);
      if (typeof data?.warning === "string" && data.warning !== "") {
        this.#answerSaid.set(at, `Answered; ${data.warning}.${typeof data.fix === "string" ? ` Fix: ${data.fix}` : ""}`);
      }
    } else {
      this.#answerSaid.set(at, answerFailed(answer.status, data));
    }
    this.#answering = null;
    this.requestUpdate();
    await this.#read(module);
    dispatchEvent(new CustomEvent(REVIEW_EVENT));
  }

  /** The shell document's colours from ui's `theme.*` as the read now gives them. */
  #applyTheme(): void {
    const keys = this.#held.sections.get("ui")?.keys ?? [];
    const now = (name: string): string | undefined => {
      const key = keys.find((item) => item.name === name);
      const value = key === undefined ? undefined : valueOf(key) ?? defaultOf(key);
      return typeof value === "string" ? value : undefined;
    };
    const mode = now("theme.mode");
    if (mode === undefined || !MODES.includes(mode)) return;
    try {
      setTheme(mode as ThemeMode, now("theme.palette"));
    } catch {
      // A theme name setTheme refuses keeps the colours shown.
    }
  }

  /** The shell document's `data-panel-keys` from ui's `panels.keys` as the read now gives
   * it, so this tab's keys and tooltips follow at once. Another tab follows when it next
   * loads. */
  #applyPanelKeys(): void {
    const key = this.#held.sections.get("ui")?.keys.find((item) => item.name === PANEL_KEYS);
    const value = key === undefined ? undefined : valueOf(key) ?? defaultOf(key);
    if (typeof value === "boolean") document.documentElement.dataset.panelKeys = value ? "on" : "off";
  }

  /** The shell document's zone and clock as the shell resolves them now, so this tab's
   * times follow a saved `time.*` at its next redraw. Another tab follows when it next
   * loads. An answer that isn't one leaves the root as it is; true when the root took it. */
  async #applyTimes(): Promise<boolean> {
    const answer = await api("ui", "api/times");
    const zone = checkedZone(answer.data?.zone);
    const clock = checkedClock(answer.data?.clock);
    if (answer.status !== 200 || zone === null || clock === null) return false;
    document.documentElement.dataset.timeZone = zone;
    document.documentElement.dataset.clock = clock;
    return true;
  }

  /** The confirm's button: saves what it confirmed, then leaves when `Save and leave` asked. */
  async #confirmed(module: string): Promise<void> {
    const results = await this.#save(module, true);
    this.#leaveIfSaved(results);
  }

  #goBack(): void {
    this.#confirm = null;
    this.#answerAsk = null;
    this.#leaving = null;
    this.requestUpdate();
  }

  #discard(module: string): void {
    this.#held.pending.discard(module);
    this.#changed(module);
  }

  /** The shell asks to move off the page: the Save line asks in its own words. */
  #ask(go: () => void): void {
    this.#leave = go;
    this.#confirm = null;
    this.#answerAsk = null;
    this.requestUpdate();
    void this.updateComplete.then(() => {
      this.renderRoot.querySelector("[data-part=save]")?.scrollIntoView({ block: "nearest" });
    });
  }

  #stay(): void {
    this.#leave = null;
    this.requestUpdate();
  }

  /** `Leave without saving`: every change dropped, then the move. */
  #leaveWithout(): void {
    const go = this.#leave;
    this.#leave = null;
    for (const module of this.#held.pending.modules()) this.#held.pending.discard(module);
    this.#held.said.clear();
    // The move releases the hold itself.
    this.#release = null;
    go?.();
  }

  /** `Save and leave`: leaves only when every change was written or the file held it. */
  async #saveAndLeave(module: string): Promise<void> {
    this.#leaving = this.#leave;
    this.#leave = null;
    const results = await this.#save(module);
    this.#leaveIfSaved(results);
  }

  /** After a save `Save and leave` asked for: leaves when every change was written or the
   * file held it; otherwise stays, the answer shown. While the confirm shows, it waits. */
  #leaveIfSaved(results: SaveResult[] | null): void {
    if (this.#confirm !== null) return;
    const go = this.#leaving;
    this.#leaving = null;
    if (go !== null && results !== null && allSaved(results) && this.#held.pending.total() === 0) go();
    this.requestUpdate();
  }

  // --- drawing ------------------------------------------------------------------------------

  protected updated(changed: PropertyValues): void {
    super.updated(changed);
    if (this.#held.address !== null && this.#slowTimer !== null && this.#held.sections.has(this.#held.address.module)) {
      clearTimeout(this.#slowTimer);
      this.#slowTimer = null;
    }
  }

  render() {
    if (this.#failed !== null) {
      return html`<div class="moxi-page">${this.#header()}<div class="notice failed" data-part="failed"><span class="mk"><moxi-ui-icon
          name="problem"></moxi-ui-icon></span><div class="words"><p class="sum" data-line="failed">${this.#failed}</p>
        <button type="button" class="moxi-button moxi-small" @click=${() => this.#retry()}>Try again</button></div></div></div>`;
    }
    const at = this.#held.address;
    const query = this.#held.query.trim();
    const listed = this.#held.listed;
    let body;
    if (listed !== null && query !== "") body = this.#found(query, listed);
    else if (listed !== null && at?.view === "changed") body = this.#changedView(listed, at.module);
    else {
      body = html`<div class="cols">
        ${this.#list(true)}
        <section class="pane" data-part="pane" data-module=${at?.module ?? nothing}>${this.#pane()}</section>
      </div>`;
    }
    return html`<div class="moxi-page">${this.#header()}${this.#findField()}${body}</div>`;
  }

  /** The page's name and, once the read lists its modules, its counts: the changed
   * settings only once every section is in. */
  #header() {
    const parts = settingsSummary(this.#held.listed, this.#held.sections, this.#phone());
    return html`<header class="moxi-header"><div>
      <h1 class="moxi-title">Settings</h1>
      ${parts.length > 0 ? html`<p class="moxi-summary" data-line="summary">${parts.map((part, i) => html`${i > 0 ? " · " : ""}${part.figure
        !== null ? html`<b>${part.figure}</b>` : nothing}${part.text}${part.code ? html`<code>${part.code}</code>` : nothing}`)}</p>`
        : nothing}
    </div></header>`;
  }

  #findField() {
    const text = this.#held.query;
    return html`<div class="moxi-toolbar"><div class="find" data-part="find"><moxi-ui-icon name="find"></moxi-ui-icon>
      <input type="text" aria-label="Find a setting" placeholder="Find a setting" autocomplete="off" spellcheck="false"
        .value=${live(text)} @input=${(event: Event) => this.#search((event.target as HTMLInputElement).value)}
        @keydown=${(event: KeyboardEvent) => { if (event.key === "Escape" && text !== "") { event.preventDefault(); this.#clear(); } }}>
      ${text !== "" ? html`<button type="button" class="link dim" data-act="clear" @click=${() => this.#clear()}>Clear</button>`
        : nothing}
    </div></div>`;
  }

  /** `still reading <k> modules` after a count, while sections are out. */
  #partial(reading: string | null) {
    return reading !== null ? html` · <span data-line="partial">${reading}</span>` : nothing;
  }

  /** Find's results for `query`: the count and what it reads, then each module's group; or,
   * matching nothing once every section is in, the list beside the help. */
  #found(query: string, listed: string[]) {
    const { sections, showAll } = this.#held;
    const found = find(query, listed, sections, this.#phone(), showAll);
    const head = (count: unknown) => html`<div class="resh" data-part="found-head">
      <span data-line="count">${count}</span><span data-line="reads">${FIND_READS}</span></div>`;
    // A key another page edits answers with its sentence, even when no drawn key matches.
    const elsewhere = found.elsewhere.map((line) => html`<p class="aside" data-line="elsewhere">${line}</p>`);
    if (found.none !== null) {
      return html`${head(found.none)}<div class="cols">
        ${this.#list(false)}
        <section class="pane" data-part="help"><p class="note help" data-line="help">${FIND_HELP}</p>
          ${elsewhere}${this.#leave !== null ? this.#leaveLine(null) : nothing}</section>
      </div>`;
    }
    return html`${head(html`${found.count}${this.#partial(found.reading)}`)}
      ${this.#groups(found.groups, query, "found")}
      ${elsewhere}
      ${this.#groupsAsk(found.groups)}`;
  }

  /** The changed view: every drawn key changed from its default, by module, and the way back. */
  #changedView(listed: string[], back: string) {
    const view = changedView(listed, this.#held.sections, this.#phone(), back);
    return html`<div class="resh" data-part="found-head">
        <span data-line="count">${view.count}${this.#partial(view.reading)}</span>
        <a href=${`/m/ui/settings/${back}`} class="back" data-act="back"
          @click=${(event: MouseEvent) => this.#openModule(event, back)}>${view.back}</a></div>
      ${this.#groups(view.groups, "", "changed")}
      ${this.#groupsAsk(view.groups)}`;
  }

  /** Each module's group: its name, which opens it, and its tally at the left; its rows,
   * `Show them`, and its own Save line while it holds a change, at the right. */
  #groups(groups: Group[], query: string, kind: "found" | "changed") {
    if (groups.length === 0) return nothing;
    return html`<div class="res" data-part=${kind}>${groups.map((group) => {
      const section = this.#held.sections.get(group.module) as Section;
      const saving = this.#saving === group.module;
      return html`<section class="moxi-section" data-group-of=${group.module}>
        <div class="moxi-section-head"><h2><a href=${`/m/ui/settings/${group.module}`} data-open=${group.module}
            @click=${(event: MouseEvent) => this.#openModule(event, group.module)}>${group.module}</a></h2>
          <span class="moxi-note" data-line="tally">${group.tally}</span></div>
        <div class="pane" data-part="group" data-module=${group.module}>
          <div class="moxi-box rows">
            ${group.keys.map((key) => this.#row(section, key, readonlyKey(section, key) || saving, query))}
            ${group.more !== null ? html`<p class="morein" data-line="more-in">${group.more.replace(/ · Show them$/, "")} · <button
                type="button" class="moxi-button moxi-quiet moxi-small" data-act="show-all"
                @click=${() => this.#showAll(group.module)}>Show them</button></p>` : nothing}
          </div>
          ${this.#groupSave(section)}
        </div>
      </section>`;
    })}</div>`;
  }

  #showAll(module: string): void {
    this.#held.showAll.add(module);
    this.requestUpdate();
  }

  /** A group's Save line: while its module holds a change, saves, confirms, or says how its
   * last save went. The leave ask shows once, after the groups, in its place. */
  #groupSave(section: Section) {
    const module = section.module;
    if (this.#leave !== null) return nothing;
    const busy = this.#held.pending.count(module) > 0 || this.#saving === module || this.#confirm === module
      || this.#held.said.has(module);
    return busy ? this.#saveLine(section, true) : nothing;
  }

  /** The leave ask under the groups; `Save and leave` is offered when the one module holding
   * changes has its group drawn. */
  #groupsAsk(groups: Group[]) {
    if (this.#leave === null) return nothing;
    const held = this.#held.pending.modules();
    const shown = held.length === 1 && groups.some((group) => group.module === held[0]) ? held[0] : null;
    return this.#leaveLine(shown);
  }

  /** The list of modules; `current` marks the one shown (none while Find shows its help). */
  #list(current: boolean) {
    const { listed, sections, error, address, pending } = this.#held;
    if (listed === null) return html`<nav class="mods" data-part="list" aria-label="Modules" data-reading></nav>`;
    const total = totalChanged(listed, sections, this.#phone());
    // While a listed module's section is out, the list says so to whoever reads its marks.
    return html`<nav class="mods" data-part="list" aria-label="Modules" ?data-reading=${total === null}>
      ${listGroups(listEntries(listed, sections, this.#phone())).map((group) => html`<p class="glabel" data-line="group">${group.label}</p>
        ${group.entries.map((entry) => {
          const shown = current && address?.view === "module" && address.module === entry.module;
          const held = pending.count(entry.module);
          return html`<a href=${`/m/ui/settings/${entry.module}`} data-list=${entry.module} class=${held > 0 ? "u" : ""}
              aria-current=${shown ? "page" : nothing} @click=${(event: MouseEvent) => this.#openModule(event, entry.module)}
            >${entry.module}${entry.changed !== null ? html`<span class="moxi-chip moxi-count" data-line="count"
              title=${`${entry.changed} changed from the default`}>${entry.changed}</span>` : nothing}</a>
            ${held > 0 ? html`<span class="under" data-line="unsaved">${held} not saved</span>` : nothing}
            ${entry.unreadable ? html`<span class="under" data-line="unreadable">can't be read</span>` : nothing}`;
        })}`)}
      ${total !== null && total > 0 ? html`<a class="total" href="/m/ui/settings/changed" data-line="changed"
          @click=${(event: MouseEvent) => this.#openChanged(event)}>All changed<span class="moxi-chip moxi-count"
          >${total}</span></a>` : nothing}
      ${error !== null ? html`<p class="error" data-line="error">${error}</p>` : nothing}
    </nav>`;
  }

  #pane() {
    const at = this.#held.address;
    if (at === null) return this.#slow ? html`<p class="note" data-line="reading">${READING}</p>` : nothing;
    const section = this.#held.sections.get(at.module);
    const missing = at.missing !== null ? html`<p class="missing" data-line="missing">${at.missing}</p>` : nothing;
    // The leave ask shows whatever the pane holds.
    const ask = this.#leave !== null ? this.#leaveLine(at.module) : nothing;
    switch (paneState(section)) {
      case "reading":
        return html`${this.#slow ? html`<p class="note" data-line="reading">${READING}</p>` : nothing}${ask}${missing}`;
      case "unreadable": {
        const it = section as Section;
        return html`${this.#paneHead(it)}${this.#unreadable(it)}${ask}${this.#foot(it)}${missing}`;
      }
      case "empty":
        return html`${this.#paneHead(section as Section)}<moxi-ui-empty icon="settings" line=${NOTHING_HERE}
          data-line="empty"></moxi-ui-empty>${ask}${this.#foot(section as Section)}${missing}`;
      default:
        return html`${this.#paneHead(section as Section)}${this.#rows(section as Section, at)}${this.#saveLine(section as Section)}${this.#foot(section as Section)}${missing}`;
    }
  }

  /** The pane's head: the module's name, `<n> changed` when any is, and at the right the
   * file its keys are kept in. */
  #paneHead(section: Section) {
    const changed = changedCount(section, this.#phone());
    return html`<div class="phead" data-part="pane-head">
      <h2 data-line="name">${section.module}</h2>
      ${changed > 0 ? html`<span class="dim" data-line="changed-count">${changed} changed</span>` : nothing}
      ${section.file ? html`<span class="file" data-line="file">Kept in <code>${section.file}</code></span>` : nothing}
    </div>`;
  }

  /** A failure notice: its words at 600, then its fix as code with Copy. */
  #failure(part: string, line: string, words: string, fixLine: string, fix: string | null) {
    return html`<div class="notice" data-part=${part}><span class="mk"><moxi-ui-icon name="problem"></moxi-ui-icon></span>
      <div class="words"><p class="sum" data-line=${line}>${words}</p>
        ${fix ? html`<p class="fix" data-line=${fixLine}>Fix: <code>${fix}</code>
          ${this.#copyButton(fix)}</p>` : nothing}</div></div>`;
  }

  /** Why the module's own config file can't be read, and its fix. */
  #unreadable(section: Section) {
    return this.#failure("unreadable", "unreadable", unreadableWords(section), "fix", section.fix || null);
  }

  #rows(section: Section, at: Address) {
    const keys = paneKeys(section.module, section.keys);
    const { first, more } = splitMore(ownKeys(keys).filter((key) => !isInstall(key)));
    const saving = this.#saving === section.module;
    const off = section.readonly || saving;
    const phone = section.module === PHONE_MODULE ? this.#phoneGroup(section, at, off) : nothing;
    const head = html`${section.error !== null ? this.#unreadable(section) : nothing}${this.#install(section, off)}`;
    const tables = this.#tables(section, keys, saving);
    if (more === null) {
      const box = first.length > 0 ? html`<div class="moxi-box rows" data-part="rows">${this.#blocks(section, first, off)}</div>` : nothing;
      return html`${head}${box}${tables}${phone}`;
    }
    const words = moreWords(more);
    return html`${head}<div class="moxi-box rows" data-part="rows">${this.#blocks(section, first, off)}
      <div class="more" data-part="more" ?data-open=${at.more}>
        <span><b>More</b><span data-line="more">${words.text}${words.changed ? ` · ${words.changed}` : ""}</span></span>
        <button type="button" class="moxi-button moxi-quiet moxi-small" aria-expanded=${String(at.more)}
          @click=${() => this.#toggleMore()}>${at.more ? "Hide" : "Show"}<moxi-ui-icon name="chevron"></moxi-ui-icon></button>
      </div>
      ${at.more ? this.#blocks(section, more, off) : nothing}</div>${tables}${phone}`;
  }

  /** The module's install choices, first in its pane, under their sub-head and line. */
  #install(section: Section, off: boolean) {
    const choices = installChoices(section.module, readKeys(section));
    if (choices.length === 0) return nothing;
    return html`<section class="psec inst" data-part="install">
      <div class="sech"><h3 class="subh" data-group="install">${INSTALL_HEAD}</h3>
        <p class="tbll" data-line="install-line">${INSTALL_LINE}</p></div>
      <div class="moxi-box rows">${choices.map((key) => this.#choice(section, key, off))}</div>
    </section>`;
  }

  /** One install choice: the row for a settled choice, the question and row for an
   * answered one, and On, Off and Confirm for an open one. */
  #choice(section: Section, key: Setting, off: boolean) {
    const install = key.install as Install;
    const module = section.module;
    const at = `${module}/${key.name}`;
    const said = this.#answerSaid.get(at);
    if (install.settled === true && !install.answered) {
      const suggestOn = module === "turns" && key.name === "guards.removal" && valueOf(key) === false;
      return html`<div class="ask" data-install=${key.name} data-settled>${this.#row(section, key, off)}
        ${suggestOn ? html`<div class="l2 dl"><span class="nt" data-line="suggested">suggested on</span></div>` : nothing}
      </div>`;
    }
    const question = html`<p class="q" data-line="question">${questionWords(install)}</p>`;
    const saidLine = said !== undefined ? html`<div class="l2 dl"><span class="said" data-line="answer-said">${said}</span></div>`
      : nothing;
    if (install.answered) {
      return html`<div class="ask" data-install=${key.name} data-answered>${question}${this.#row(section, key, off)}${saidLine}</div>`;
    }
    const row: Row = rowOf(key);
    const on = this.#picks.get(at) ?? install.suggested;
    const busy = this.#answering === at;
    const locked = off || row.locked || this.#answering !== null;
    const name = html`<code class=${row.labelled ? "key" : "key own"} data-line="key">${row.name}</code>`;
    return html`<div class="ask" data-install=${key.name} data-unanswered>
      ${question}
      <div class="set" data-key=${row.name} ?data-locked=${locked}>
        <div class="l1">
          <span class="lb">${row.labelled ? html`<span data-line="label">${row.label}</span><wbr>${name}` : name}</span>
          <span class="ctl acts">
            <span class="tri" role="radiogroup" aria-label=${row.label} data-control=${row.name}>${[true, false].map((value) => html`<button
              type="button" role="radio" data-value=${value ? "on" : "off"} aria-checked=${String(value === on)}
              ?disabled=${locked} @click=${() => this.#pick(at, value)}>${value ? "On" : "Off"}</button>`)}</span>
            <button type="button" class="moxi-button" data-act="answer" ?disabled=${locked}
              @click=${() => void this.#answer(module, key.name, on)}>${busy ? "Answering…" : "Confirm"}</button>
          </span>
        </div>
        <div class="l2"><span class="said">${row.lines.map((line, i) => html`${i > 0 ? " " : ""}<span data-line="line">${line}</span>`)}</span></div>
        <div class="l2 dl"><span class="nt" data-line="unanswered">${unansweredWords(install, valueOf(key) === true)}</span></div>
      </div>
      ${saidLine}
    </div>`;
  }

  /** Each table's open block: its title, its line, then its rows under their sub-heads, or
   * its file's error and fix. Its rows are read-only only while a save runs. */
  #tables(section: Section, keys: Setting[], saving: boolean) {
    return tablesOf(section.keys, keys).map((table) => html`<section class="psec tbl" data-part="table" data-table=${table.title}>
      <div class="sech"><h3 class="tblh" data-line="table-title">${table.title}</h3>
        ${table.line !== null ? html`<p class="tbll" data-line="table-line">${table.line}</p>` : nothing}</div>
      ${table.error !== null ? this.#failure("table-error", "table-error", table.error, "table-fix", table.fix)
        : html`<div class="moxi-box rows">${this.#blocks(section, table.keys, saving)}</div>`}
    </section>`);
  }

  /** ui's Phone group, after its More, while the gateway is installed: `Phone access` and
   * its other keys as rows, then the phones. A state that can't be read says so instead. */
  #phoneGroup(section: Section, at: Address, off: boolean) {
    const { gateway, gatewayError } = this.#held;
    const head = html`<div class="sech"><h3 class="subh" data-group="phone">${PHONE_HEAD}</h3></div>`;
    if (gateway === null && gatewayError !== null) {
      return html`<section class="psec" data-part="phone">${head}${this.#failure("phone-failed", "phone-failed", gatewayError, "", null)}</section>`;
    }
    if (gateway?.installed !== true) return nothing;
    const keys = drawnKeys(section.module, section.keys, true).filter((key) => isPhoneKey(section.module, key));
    return html`<section class="psec" data-part="phone">${head}
      ${keys.length > 0 ? html`<div class="moxi-box rows">${keys.map((key) => this.#row(section, key, off))}</div>` : nothing}
      <moxi-ui-phones .state=${gateway} ?pairing=${at.pair}
        @phone-pair=${(event: CustomEvent<{ open: boolean }>) => this.#pairing(event.detail.open)}></moxi-ui-phones>
    </section>`;
  }

  /** `Pair a phone` opened or closed: the page writes its address for it. */
  #pairing(open: boolean): void {
    const at = this.#held.address;
    if (at === null || at.view !== "module" || at.module !== PHONE_MODULE || at.pair === open) return;
    this.#held.address = { ...at, pair: open, missing: null };
    try {
      setAddress("ui", addressOf(this.#held.address));
      this.#path = location.pathname;
    } catch {
      // The panel shown is not ui's (the page placed by hand): the address stays.
    }
    this.requestUpdate();
  }

  #blocks(section: Section, keys: Setting[], off: boolean) {
    return blocksOf(keys).map((block) => html`
      ${block.group ? html`<div class="subh" data-group=${block.group}>${block.group}</div>` : nothing}
      ${block.keys.map((key) => this.#row(section, key, off))}`);
  }

  /** One row; `query`, when given, is underlined where the row's words match it. */
  #row(section: Section, key: Setting, off: boolean, query = "") {
    const module = section.module;
    const pending = this.#held.pending;
    const shown = shownKey(pending, module, key);
    const row: Row = rowOf(shown);
    const locked = off || row.locked;
    const held = pending.heldLine(module, section.keys, row.name);
    const note = pending.noteOf(module, row.name);
    const warned = held?.hurts === true || staysWarned(key, valueOf(shown));
    const copied = this.#copied === row.name ? html`<span class="copied" data-line="copied">Copied</span>` : nothing;
    const name = html`<code class=${row.labelled ? "key" : "key own"} title="Copy the key" role="button" tabindex="0"
        data-line="key" @click=${() => this.#copy(row.name)}
        @keydown=${(event: KeyboardEvent) => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); this.#copy(row.name); } }}
      >${this.#marked(row.name, query)}</code>`;
    const said = note !== undefined || row.lines.length > 0 || row.defaults !== null || held !== null;
    const classes = ["set", held !== null ? "un" : "", warned ? "dg" : ""].filter(Boolean).join(" ");
    const lines = note !== undefined || row.lines.length > 0;
    const foot = held !== null || row.defaults !== null;
    return html`<div class=${classes} data-key=${row.name} ?data-locked=${locked} ?data-held=${held !== null}
        ?data-changed=${changedEdge(key)}>
      <div class="l1">
        <span class="lb">${row.labelled ? html`<span data-line="label">${this.#marked(row.label, query)}</span><wbr>${name}` : name}${copied}</span>
        <span class="ctl">${this.#control(module, key, row, locked, { danger: warned })}</span>
      </div>
      ${row.control.kind === "switches" ? nothing : this.#under(module, key, row, locked, { danger: warned })}
      ${said && lines ? html`<div class="l2">
        <span class="said">${note !== undefined ? this.#note(note.text, note.copy)
          : row.lines.map((line, i) => html`${i > 0 ? " " : ""}<span data-line="line">${this.#marked(line, query)}</span>`)}</span>
      </div>` : nothing}
      ${said && foot ? html`<div class="l2 dl">${held !== null ? this.#heldLine(module, row.name, held.text, held.hurts)
          : row.defaults !== null ? html`<span class="nt" data-line="default">default ${row.defaults.words}${row.defaults.reset
          ? html` · <button type="button" class="small" data-act="reset" ?disabled=${locked}
              @click=${() => { pending.reset(module, key); this.#changed(module); }}><moxi-ui-icon
              name="reset"></moxi-ui-icon>Reset</button>` : nothing}</span>` : nothing}</div>` : nothing}
      ${row.refused !== null || row.warning !== null ? html`<div class="l2 prob"><moxi-ui-icon name="problem"></moxi-ui-icon><span class="said">${row.refused !== null
          ? html`<span data-line="refused">${this.#marked(row.refused, query)}</span>` : nothing}${row.refused !== null
          && row.warning !== null ? " " : ""}${row.warning !== null
          ? html`<span data-line="warning">${this.#marked(row.warning, query)}</span>` : nothing}</span></div>` : nothing}
      ${this.#access(module, key)}
      ${row.terminal !== null ? html`<div class="l2"><span class="said"><span data-line="terminal">${row.terminal.lead} <code>${
          row.terminal.command}</code></span> ${this.#copyButton(row.terminal.command)}</span></div>` : nothing}
      ${row.control.kind === "switches" ? this.#under(module, key, row, locked, { danger: warned }) : nothing}
    </div>`;
  }

  /** Under `Phone access`, while the gateway's state is read: where phones reach it, or why
   * they can't. */
  #access(module: string, key: Setting) {
    const gateway = this.#held.gateway;
    if (gateway === null || !isPhoneKey(module, key) || key.name !== "gateway.enabled") return nothing;
    const line = accessLine(gateway);
    return line !== null ? html`<div class="l2"><span class="said" data-line="access">${line}</span></div>` : nothing;
  }

  /** `text` with each part that matches `query` underlined. */
  #marked(text: string, query: string) {
    if (query === "") return text;
    return hits(text, query).map((part) => (part.hit ? html`<span class="hit">${part.text}</span>` : part.text));
  }

  /** The words a save or a read left beside a row, `Not saved.` set off. */
  #note(text: string, copy: string | null) {
    const lead = text.startsWith("Not saved.") ? "Not saved." : null;
    return html`<span data-line="note">${lead !== null ? html`<b>${lead}</b>${text.slice(lead.length)}` : text}</span>${copy
      ? html` ${this.#copyButton(copy)}` : nothing}`;
  }

  /** `not saved · was <value> · Undo` under a row that holds a change; in the danger colour
   * when it can hurt. */
  #heldLine(module: string, name: string, text: string, hurts: boolean) {
    const [head, ...rest] = text.split(" · ");
    const words = head === "not saved" ? html`<b>${head}</b>${rest.length > 0 ? ` · ${rest.join(" · ")}` : ""}` : text;
    return html`<span class="nt" data-line="held"><span class=${hurts ? "w" : ""}>${words}</span> · <button type="button"
      class="small" data-act="undo" ?disabled=${this.#saving === module}
      @click=${() => { this.#held.pending.undo(module, name); this.#changed(module); }}>Undo</button></span>`;
  }

  #copyButton(text: string) {
    return this.#copied === text ? html`<span class="copied" data-line="copied">Copied</span>`
      : html`<button type="button" class="link" data-act="copy" @click=${() => this.#copy(text)}>Copy</button>`;
  }

  /** The control at the right of a row's first line; `danger` when the row's value can hurt. */
  #control(module: string, key: Setting, row: Row, locked: boolean, { danger }: { danger: boolean }) {
    const control: Control = row.control;
    const name = row.name;
    const at = `${module}/${name}`;
    switch (control.kind) {
      case "switch":
        return html`<moxi-ui-toggle ?on=${control.on} label=${row.label} data-control=${name} ?disabled=${locked}
          tone=${danger ? "danger" : nothing}
          @moxi-toggle-change=${(event: CustomEvent<ToggleChange>) => this.#edit(module, key, event.detail.on)}></moxi-ui-toggle>`;
      case "choices":
        return html`<moxi-ui-switch label=${row.label} data-control=${name} value=${control.selected} ?disabled=${locked}
          @moxi-switch-change=${(event: CustomEvent<SwitchChange>) => this.#edit(module, key, event.detail.value)}>
          ${control.options.map((option) => html`<moxi-ui-segment value=${option.value}>${option.words}</moxi-ui-segment>`)}
          </moxi-ui-switch>`;
      case "pick":
        return html`<span class="pick"><select class="fld" aria-label=${row.label} data-control=${name} ?disabled=${locked}
          .value=${live(control.selected)} @change=${(event: Event) => this.#edit(module, key,
            (event.target as HTMLSelectElement).value)}>${control.options.map((option) => html`<option
            value=${option.value} ?selected=${option.value === control.selected}>${option.words}</option>`)}</select><span
            class="caret" aria-hidden="true">▾</span></span>`;
      case "number":
        return html`<input class="fld num" type="text" inputmode=${control.whole ? "numeric" : "decimal"}
          aria-label=${row.label} data-control=${name} ?disabled=${locked}
          .value=${live(this.#typedOr(at, numberValue, valueOf(shownKey(this.#held.pending, module, key)), control.text))}
          @input=${(event: Event) => {
            const text = (event.target as HTMLInputElement).value;
            this.#typed.set(at, text);
            this.#edit(module, key, numberValue(text));
          }}>
          ${control.unit ? html`<span class="unit">${control.unit}</span>` : nothing}`;
      case "text":
        return html`<input class="fld txt" type="text" aria-label=${row.label} data-control=${name}
          placeholder=${control.path ? PATH_HINT : nothing} .value=${live(control.text)} ?disabled=${locked}
          @input=${(event: Event) => this.#edit(module, key, (event.target as HTMLInputElement).value)}>`;
      case "long":
      case "lines":
      case "toml": {
        const open = this.#editing.has(at);
        const edit = html`<button type="button" class="link" data-act="edit" aria-expanded=${String(open)}
          ?disabled=${locked && !open} @click=${() => this.#toggleEdit(at)}>${open ? "Done" : "Edit"}</button>`;
        if (control.kind === "lines") {
          return html`<span class="dim" data-control=${name}>${control.items.length}
            ${control.items.length === 1 ? "line" : "lines"} · ${edit}</span>`;
        }
        return html`<span data-control=${name}>${edit}</span>`;
      }
      case "names": {
        const items = this.#items(module, key);
        return html`<span class="toks" data-control=${name}>${control.items.length === 0
          ? html`<span class="dim" data-line="none">none</span>`
          : control.items.map((item, i) => html`<span class="tok" data-item=${item}>${item}<button type="button"
              class="link" aria-label=${`Remove ${item}`} data-act="remove" ?disabled=${locked}
              @click=${() => this.#edit(module, key, items.filter((_, j) => j !== i))}>×</button></span>`)}
          ${this.#adding === at
            ? html`<input class="fld add" type="text" aria-label=${`Add to ${row.label}`} data-act="item"
                @keydown=${(event: KeyboardEvent) => this.#addKey(event, module, key)}
                @blur=${(event: FocusEvent) => this.#addItem(module, key, (event.target as HTMLInputElement).value)}>`
            : html`<button type="button" class="link dim" data-act="add" ?disabled=${locked}
                @click=${() => this.#startAdding(at)}>Add</button>`}</span>`;
      }
      case "rows":
        return html`<button type="button" class="link dim" data-control=${name} data-act="add" ?disabled=${locked}
          @click=${() => this.#edit(module, key, [...this.#items(module, key),
            Object.fromEntries(control.columns.map((column) => [column, ""]))])}>Add a row</button>`;
      case "switches":
        return nothing;
      case "word":
        return html`<span data-control=${name} data-line="word">${control.text}</span>`;
    }
  }

  /** The text typed at `at` while it reads as `value`, else `text`. */
  #typedOr(at: string, read: (text: string) => unknown, value: unknown, text: string): string {
    const typed = this.#typed.get(at);
    return typed !== undefined && same(read(typed), value) ? typed : text;
  }

  #startAdding(at: string): void {
    this.#adding = at;
    this.requestUpdate();
    void this.updateComplete.then(() => (this.renderRoot.querySelector("input[data-act=item]") as HTMLInputElement | null)?.focus());
  }

  /** Enter adds the item typed, Escape leaves it. */
  #addKey(event: KeyboardEvent, module: string, key: Setting): void {
    const input = event.target as HTMLInputElement;
    if (event.key === "Enter") {
      event.preventDefault();
      const text = input.value;
      input.value = "";
      this.#addItem(module, key, text);
    } else if (event.key === "Escape") {
      event.preventDefault();
      input.value = "";
      this.#adding = null;
      this.requestUpdate();
    }
  }

  /** What a row draws under its first line: a long text's first line (the whole text
   * while Edit is open), a list's first item (a field per item while open), a table's TOML
   * while open, a table of rows, a switch table's entries; `danger` when the row's value
   * can hurt. */
  #under(module: string, key: Setting, row: Row, locked: boolean, { danger }: { danger: boolean }) {
    const control = row.control;
    const open = this.#editing.has(`${module}/${row.name}`);
    switch (control.kind) {
      case "long":
        return open ? html`<textarea class="fld" aria-label=${row.label} data-field=${row.name} ?disabled=${locked}
            .value=${live(control.text)} @input=${(event: Event) => this.#edit(module, key,
              (event.target as HTMLTextAreaElement).value)}></textarea>`
          : html`<span class="wide" data-line="first">${control.first}</span>`;
      case "toml":
        return open ? html`<textarea class="fld" aria-label=${row.label} data-field=${row.name} ?disabled=${locked}
            .value=${live(control.text)} @input=${(event: Event) => this.#editToml(module, key,
              (event.target as HTMLTextAreaElement).value)}></textarea>` : nothing;
      case "lines": {
        if (!open) return control.first ? html`<span class="wide" data-line="first">${control.first}</span>` : nothing;
        const items = this.#items(module, key);
        return html`<div class="items" data-field=${row.name}>${control.items.map((item, i) => html`<div class="item">
            <input class="fld" type="text" aria-label=${`${row.label}, line ${i + 1}`} ?disabled=${locked}
              .value=${live(item)} @input=${(event: Event) => this.#edit(module, key, items.map((old, j) =>
                (j === i ? this.#item(key, (event.target as HTMLInputElement).value) : old)))}>
            <button type="button" class="link dim" data-act="remove" ?disabled=${locked}
              @click=${() => this.#edit(module, key, items.filter((_, j) => j !== i))}>Remove</button></div>`)}
          <span><button type="button" class="link dim" data-act="add" ?disabled=${locked}
            @click=${() => this.#edit(module, key, [...items, ""])}>Add a line</button></span></div>`;
      }
      case "rows": {
        const items = this.#items(module, key);
        const read = (key.json !== undefined ? valueOf(key) : null) as Record<string, unknown>[] | null;
        // A cell whose value read is no string takes what is typed as JSON when it reads as JSON.
        const parse = (i: number, column: string) => (text: string): unknown => {
          const before = Array.isArray(read) ? read[i]?.[column] : undefined;
          if (before === undefined || typeof before === "string") return text;
          try {
            return JSON.parse(text);
          } catch {
            return text;
          }
        };
        const cell = (i: number, column: string, text: string): void => {
          this.#typed.set(`${module}/${row.name}/${i}.${column}`, text);
          const value = parse(i, column)(text);
          this.#edit(module, key, items.map((item, j) => (j === i ? { ...(item as object), [column]: value } : item)));
        };
        // The columns are set from code: the shell's policy blocks a style attribute.
        const columns = `repeat(${control.columns.length}, minmax(0, 1fr)) auto`;
        return html`<div class="table" role="table" aria-label=${row.label}
            ${ref((el) => (el as HTMLElement | undefined)?.style.setProperty("grid-template-columns", columns))}>
          <div class="trow" role="row">${control.columns.map((column) => html`<span class="h" role="columnheader">${column}</span>`)}<span></span></div>
          ${control.rows.map((item, i) => html`<div class="trow" role="row">${control.columns.map((column) => html`<input class="fld" type="text"
              aria-label=${`${column}, row ${i + 1}`} data-cell=${`${i}.${column}`} ?disabled=${locked}
              .value=${live(this.#typedOr(`${module}/${row.name}/${i}.${column}`, parse(i, column), item[column],
                cellText(item[column])))}
              @input=${(event: Event) => cell(i, column, (event.target as HTMLInputElement).value)}>`)}
            <button type="button" class="link dim" data-act="remove" ?disabled=${locked}
              @click=${() => this.#edit(module, key, items.filter((_, j) => j !== i))}>Remove</button></div>`)}
        </div>`;
      }
      case "switches":
        return html`<div class="entries">${control.toggles.map((toggle) => this.#entry(module, key, row, toggle, locked, { danger }))}</div>`;
      default:
        return nothing;
    }
  }

  /** One entry of a switch table: its switch, its lines, and what it holds not saved;
   * `danger` when its row's value can hurt. */
  #entry(module: string, key: Setting, row: Row, toggle: Toggle, locked: boolean, { danger }: { danger: boolean }) {
    const pending = this.#held.pending;
    const section = this.#held.sections.get(module);
    const held = pending.heldLine(module, section?.keys ?? [key], toggle.key);
    const note = pending.noteOf(module, toggle.key);
    const entry = (Array.isArray(key.entries) ? key.entries : []).find((item) => item?.key === toggle.key);
    const lines = [toggle.line, toggle.locked ? LOCKED : null].filter((line): line is string => line !== null);
    return html`<div class=${held !== null ? "entry un" : "entry"} data-entry=${toggle.key}>
      <span>${toggle.label}</span>
      <moxi-ui-toggle ?on=${toggle.on} label=${`${row.label} ${toggle.label}`}
        data-control=${toggle.key} ?disabled=${locked || toggle.locked} tone=${danger ? "danger" : nothing}
        @moxi-toggle-change=${(event: CustomEvent<ToggleChange>) => {
          pending.editEntry(module, key, entry?.name ?? toggle.label, event.detail.on); this.#changed(module); }}
      ></moxi-ui-toggle>
      ${lines.length > 0 || held !== null || note !== undefined ? html`<span class="l2">
        <span class="said">${note !== undefined ? this.#note(note.text, note.copy)
          : lines.map((line) => html`<span data-line="line">${line}</span> `)}</span>
        ${held !== null ? this.#heldLine(module, toggle.key, held.text, held.hurts) : nothing}</span>` : nothing}
    </div>`;
  }

  /** The Save line at the pane's foot: what is held, or what the last save answered, with
   * Discard and Save; the confirm in its place when a change or an install choice's answer
   * can hurt, and the leave ask
   * when the shell asks to move. `named`, a group's line in Find or the changed view, says
   * which module its count is in. */
  #saveLine(section: Section, named = false) {
    const module = section.module;
    if (this.#leave !== null) return this.#leaveLine(module);
    const keys = section.keys;
    const pending = this.#held.pending;
    const changes = pending.changes(module, keys);
    const asked = this.#answerAsk?.module === module ? this.#answerAsk : null;
    const choice = asked !== null ? keys.find((key) => key.name === asked.key) : undefined;
    const answerConfirm = asked !== null && choice?.install?.answered === false && choice.install.settled !== true
      ? answerConfirmOf(keys, asked.key, asked.on) : null;
    if (asked !== null && answerConfirm !== null) {
      return this.#confirmLine(answerConfirm, () => void this.#answer(module, asked.key, asked.on, true));
    }
    if (this.#confirm === module) {
      const confirm = confirmOf(keys, changes);
      if (confirm !== null) return this.#confirmLine(confirm, () => void this.#confirmed(module));
    }
    const saving = this.#saving === module;
    const said = this.#held.said.get(module);
    const text = saving || said === undefined ? heldWords(keys, changes, saving) : said;
    const [head, ...rest] = text.split(" · ");
    const bold = /^\d+ (not saved|of \d+ saved)/.exec(head);
    const where = named && bold?.[1] === "not saved" ? ` in ${module}` : "";
    const words = bold !== null
      ? html`<b>${bold[0]}</b>${where}${head.slice(bold[0].length)}${rest.length > 0 ? ` · ${rest.join(" · ")}` : ""}` : text;
    const open = changes.length > 0 && !saving;
    return html`<div class="savebar"><div class="save" data-part="save" data-state=${saving ? "saving" : open ? "held" : "rest"}>
      <p class="msg" data-line="save">${words}</p>
      <span class="btns">${open ? html`<button type="button" class="moxi-button moxi-quiet" @click=${() => this.#discard(module)}
          >Discard</button>` : nothing}
        <button type="button" class=${open ? "moxi-button moxi-primary" : "moxi-button"} ?disabled=${!open}
          @click=${() => void this.#save(module)}>Save</button></span>
    </div></div>`;
  }

  /** The confirm in the Save line's place: each act's question and sentence, Go back, and
   * the button that goes on with `go`. */
  #confirmLine(confirm: Confirm, go: () => void) {
    return html`<div class="savebar"><div class="save conf" data-part="save" data-state="confirm">
      <p class="msg" data-line="save">${confirm.asks.map((ask, i) => html`${i > 0 ? " " : ""}<b class="w"
        data-line="ask">${ask.ask}</b> ${ask.confirm}`)} ${confirm.rest}</p>
      <span class="btns"><button type="button" class="moxi-button moxi-quiet" @click=${() => this.#goBack()}>${confirm.back}</button>
        <button type="button" class="moxi-button wn" @click=${go}>${confirm.button}</button></span>
    </div></div>`;
  }

  /** The ask when the shell would move off the page with changes held; `shown` is the module
   * whose changes `Save and leave` would save, when only it holds any. */
  #leaveLine(shown: string | null) {
    const pending = this.#held.pending;
    const labels = (module: string): string[] => {
      const keys = this.#held.sections.get(module)?.keys ?? [];
      return pending.changes(module, keys).map((change) => changeLabel(keys, change.name));
    };
    const ask = leaveAsk(pending, shown, labels);
    if (ask === null) return nothing;
    const [question, ...lines] = ask.lines;
    const one = ask.buttons.includes("Save and leave");
    const [lead, ...tail] = one ? question.split("? ") : [question.replace(/\?$/, ""), ""];
    return html`<div class="savebar"><div class="save conf" data-part="save" data-state="leave">
      <p class="msg" data-line="save"><b>${lead}?</b>${one ? ` ${tail.join("? ")}` : nothing}
        ${lines.map((line) => html`<span data-line="leave">${line}</span>`)}</p>
      <span class="btns">${one
        ? html`<button type="button" class="moxi-button moxi-quiet" @click=${() => this.#stay()}>Stay</button>
          <button type="button" class="moxi-button moxi-quiet" @click=${() => this.#leaveWithout()}>Leave without saving</button>
          <button type="button" class="moxi-button moxi-primary" @click=${() => void this.#saveAndLeave(shown as string)}
            >Save and leave</button>`
        : html`<button type="button" class="moxi-button moxi-quiet" @click=${() => this.#leaveWithout()}>Leave without saving</button>
          <button type="button" class="moxi-button" @click=${() => this.#stay()}>Stay</button>`}</span>
    </div></div>`;
  }

  /** Under the module's rows: the files its tables are kept in, and the link to its page. */
  #foot(section: Section) {
    const page = this.#pageOf(section.module);
    const tables = tablesOf(section.keys, []).map(tableFileWords).filter((line): line is string => line !== null);
    return html`<div class="foot" data-part="foot">
      <span class="files">${tables.map((line) => html`<span class="file" data-line="table-file">${line}</span>`)}</span>
      ${page !== null ? html`<a href=${`/m/${section.module}/${page.route}`} data-module=${section.module}
        data-route=${page.route} data-line="page">${page.title}</a>` : nothing}
    </div>`;
  }

  /** The module's own page by the band's name for it; ui's is Modules. */
  #pageOf(module: string): { route: string; title: string } | null {
    if (module === "ui") return { route: "modules", title: "Modules" };
    if (!installed(module)) return null;
    const page = components(module).find((comp) => comp.name === "page");
    return page ? { route: "", title: page.title } : null;
  }
}

/** A table cell's value as the text in its field. */
function cellText(value: unknown): string {
  if (value === null || value === undefined) return "";
  return typeof value === "string" ? value : JSON.stringify(value);
}

if (!customElements.get(TAG)) customElements.define(TAG, UiSettings);
