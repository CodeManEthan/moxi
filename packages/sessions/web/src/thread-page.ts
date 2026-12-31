// <moxi-sessions-thread route="<harness>/<session>">: one session's page, which sessions'
// page places at a session's address. Its head names the session and says what it runs
// on; under it the session's thread, `Earlier` to page back, its subagents (`view.ts`) and,
// at the desk, the dock.
//
// The head: the link back to the list, the session's name and where it runs, launcher's
// state of a running launch (its own `state` component, placed beside the name), and
// `Refresh` on one line; a Codex subagent thread or an OpenCode child session also names
// its parent session there as a link to the parent's page; under it the facts, one line
// each: `Session`; `Now`, turns' turn
// and the open questions, which never block it; `Round`, the step of each round the name
// is on while the session holds it; `Cache`; and `Mail from`, who mailed the name in the
// newest span, each pressable to its latest message, what it sent and the mail held for
// it. Then `Details`, which shows and hides the header's other facts, `Copy id`, and, for
// a session no launch runs now, its `Resume` command with `Copy`, and while its cache is
// cold, what resuming costs (usage's figure). Then the Activity line: a chip per kind with
// its count and level, `Levels` and `Just the chat`; the `Levels` row under it sets each
// kind's level with the kit's switch, or shows or hides one kind alone. What each says, and which module it comes from, is `thread.ts`'s and
// `activity.ts`'s. A module not installed is not read and its fact is left out with no
// gap; a read that fails drops only its own fact.
//
// The dock, at the desk only, holds rounds' `answers` block for the session's open
// questions (folded at first at 720 px and under), the agents turns says are busy and the
// shells that read running (`shells.ts`), and comms' `send` block while the session holds
// its name. The dock stands at the window's bottom and grows up as its blocks arrive, so a
// press that goes down on one of the page's buttons, links or switch segments (a level in
// the `Levels` row) and comes up off it still counts, if the pointer stayed inside the box
// it went down on: the dock grew over it, and the browser's click goes elsewhere. A press
// dragged off that box counts for nothing.
//
// The page sits in the kit's frame, whose reading pane (540 px at the desk, the whole
// screen at 720 px and under) holds one of three things. A Claude Code subagent, opened from
// a busy chip in the dock, a Background card or the subagents list, shows its transcript
// there (`pane.ts`) under its own address, `claude/<session>/<agent>`, which opens the
// parent's page with the pane on it; closing it writes the session's address back. Or the
// one answer place: `Questions N` at the right of the head line, at the desk, opens rounds'
// `answers` block for each running session holding an open question, and a question new
// in another running session raises the kit's toast, whose `Show` opens the same pane. Or
// a background shell, opened from its Background card or its chip in the dock: its
// command, folder, times and exit, and the last of its output in a fixed-width block.
//
// A session the list does not hold (a thread another one started) keeps the view's own
// heading and its facts in the open, as before.
//
// Reads: every one at the page's open, on `Refresh` and when its tab is shown again, and
// every 30 s while the tab is shown. Then each topic reads only its own: launcher's
// running launches and cache's clocks follow their topics; a turn's start or end on turns'
// topic reads the records, the head, comms' mail and senders, and turns' kept hook results;
// comms' topic `roster` reads the names again when the name's row changes and the mail and
// senders when the mail waiting for it does; rounds' topic `rounds` reads rounds' read of
// the name. `Earlier` reads the mail and the kept hook results back to its records. A
// turn's start or end, or a change to the shells turns lists for the session, reads its
// shells again; and while the pane is open on a running shell and the tab is shown, its
// shells are read every 2 s.
//
// Hooks: an OpenCode session's store marks no refusal, so where turns is installed and
// offers its page, the page reads the refusals turns' plugin kept for the session's own id
// (`/m/turns/api/hooks`) since the oldest turn read, and draws each as a Hooks item after
// its call, or by its time where its call isn't read: in the thread, or among the records
// of a session the list does not hold (an OpenCode child session). Every other harness's
// hook records come with the session's own records.
//
// With launcher installed, opening a Claude Code session asks launcher once whether a
// launch holds it (`/api/state`); where launcher refuses it as never launched and its head
// says a person started it, the line at the session's start says it was started by hand
// (`startedLine`). At the desk it also asks whether launcher can resume the session; where
// it can, `Resume` in the head opens Home's box on that session.
//
// An older session, one that only a folder kept for older sessions holds, opens here too:
// when the first read of its turns is refused, the view asks once more with the older
// sessions' key, and every later read of the opening carries it (`view.ts`). Under its
// facts one line says where it is kept and that it can't be resumed from there; it has no
// `Resume`, no command and no message box, whatever launcher says. When its shells could
// not all be read, a line says so in place of showing a session with none. While its turns
// are refused (its folder isn't answering), the status line alone says why: the refused
// subagents draw no box of their own.

import { css, html, nothing, unsafeCSS } from "lit";
import type { PropertyValues } from "lit";
import { keyed } from "lit/directives/keyed.js";
import { repeat } from "lit/directives/repeat.js";
import {
  api, components, gateway, installed, listKeys, navigate, place, setAddress, subscribe, times, toast,
} from "/m/ui/client.js";
import type { FrameElement, ListKeys, SwitchChange } from "/m/ui/client.js";

import {
  bgWords, chatOnly, chatPressed, countsOf, deliveryWords, firstLine, freshKeys, HIDE_LEVELS, HIDE_ONLY, hideOnly, hooksPath,
  hookWords, JUST_THE_CHAT, keptAmong, keptCut, KIND_COLOURS, KIND_NAMES, KIND_WORDS, KINDS, kindOf, LEVEL_CHOICES, levelOf, LEVELS,
  LEVELS_ITEM, LEVELS_NOTE, loadedFrom, MAIL_PAGES, MAIL_STATE_PATH, mailPath, namedPath, omittedAtMinimal, openQuestions, parseKept,
  parseLevels, parseMailPage, parseNamed, parseOperators, roundNowWords, roundWords, SHOW_EVERYTHING, SHOW_ONLY, showOnly,
  spanBounds, startHooksOf, startWords, threadOf, toolsWords, toWords,
} from "./activity.ts";
import type { KeptHook, Kind, Level, Mail, Named, ThreadItem } from "./activity.ts";

import { clockOf, clocksRead, clocksTopic, CLOCKS_PATH, CLOCKS_TOPIC, serverNow } from "./clocks.ts";
import type { Clocks } from "./clocks.ts";
import { Feed } from "./feed.ts";
import { parseSession } from "./list-feed.ts";
import type { SessionAnswer } from "./list-feed.ts";
import { folderWords, rowName, timeWords } from "./list.ts";
import { boxResumeRoute, COPIED, COPY, COPY_ID, keptOf, openedStatus, RESUME } from "./opened.ts";
import { canResume, notLaunched, pastPath, RUNNING_PATH, RUNNING_TOPIC, statePath } from "./running.ts";
import { BASE, VIEW } from "./styles.ts";
import "./acp.ts";
import type { WaitingAsk } from "./asks.ts";
import type { DeskSessions } from "./asks-feed.ts";
import type { Live, LiveSession } from "./live.ts";
import {
  busyOf, cacheOf, coldCost, coldOf, headOf, heldWords, launchesOf, launchOf, liveOf, nameOfPath, nowWords, parseSenders, parseSpans,
  parseUsage, risen, ROSTER_PATH, ROSTER_TOPIC, rosteredOf, sendersPath, turnMark, usagePath, workingWords,
} from "./thread.ts";
import type { Launch, Sender, Senders, Span, UsageFacts } from "./thread.ts";
import type { Row } from "./feed.ts";
import { detailFields, headPath, headView, startedLine } from "./transcript.ts";
import {
  arrivals, askGroups, askWords, OPEN_THREAD, openCount, pickWords, PICK_LABEL, questionCounts, questionsLine,
  QUESTIONS_LABEL, QUESTIONS_TITLE, RUNNING_LABEL, SHOW, switchRows,
} from "./switcher.ts";
import type { Asked, SwitchRow } from "./switcher.ts";
import { CLOSE } from "./pane.ts";
import {
  LAST_4_KB, paneTail, parseLiveTails, parseShells, runningKeys, SHELL_HARNESSES, shellEndWords, shellKey, shellMiniWords,
  shellsPath, SHELLS_UNREAD, shellsUnread, shellStartWords, shellStateWords, shellWhat, shownTail, tailsLive,
} from "./shells.ts";
import type { LiveTail, Shell, Shells } from "./shells.ts";
import { SessionView } from "./view.ts";
import { entryView, fmtBytes, headerFields, headingOf, parentOf, parseRoute, routeOf, textView, windowView } from "./views.ts";
import type { EntryView, Item, Pages, Target } from "./views.ts";

const TAG = "moxi-sessions-thread";

/** How often every read is made again while the tab is shown. */
export const EVERY_MS = 30_000;
/** How often a running shell's routes are read while its pane is open and the tab shown. */
export const SHELL_EVERY_MS = 2_000;

const STYLES = [BASE, VIEW, css`
  :host { display: block; max-width: 780px; margin: 0 auto; padding: 4px 0 16px; font-size: 14px; line-height: 20px; }
  :host([data-switch]) { max-width: 1050px; }
  :host([data-pane]) { max-width: none; }
  .frame[data-switch] { display: grid; grid-template-columns: 210px minmax(0, 1fr); gap: 28px; }
  :host([data-pane]) .frame[data-switch] { display: block; }
  :host([data-pane]) .frame[data-switch] .switch { display: none; }
  :host([data-pane]) .frame[data-switch] .pick { display: block; }
  .col { min-width: 0; max-width: 780px; }
  .switch { position: sticky; top: 12px; align-self: start; min-width: 0; font-size: 13px; line-height: 18px; }
  .switch h2 { margin: 0 0 6px; padding: 0 8px; font-size: 13px; font-weight: normal; color: var(--moxi-text-dim); }
  .switch ul { display: grid; gap: 2px; margin: 0; padding: 0; list-style: none; }
  .switch li { display: grid; justify-items: start; gap: 2px; padding: 5px 8px; border-radius: var(--moxi-radius); }
  .switch li[data-current] { background: var(--moxi-bg-sunken); }
  .switch .go { display: grid; min-width: 0; width: 100%; color: var(--moxi-text); text-decoration: none; }
  .switch .go:hover .nm { text-decoration: underline; }
  .switch .nm { min-width: 0; overflow-wrap: anywhere; font-size: 14px; font-weight: 600; }
  .switch .sl { font-size: 13px; font-weight: normal; color: var(--moxi-text-dim); }
  .switch .st, .switch .past { color: var(--moxi-text-dim); }
  .ask { min-width: 0; overflow-wrap: anywhere; }
  .ask .moxi-state { display: inline-flex; align-items: center; gap: 6px; }
  .ask .moxi-need { color: var(--moxi-text); font-weight: 600; }
  .ask .detail { display: block; color: var(--moxi-text-dim); }
  .switch .q { font-weight: 600; }
  .switch .past { margin: 12px 0 0; padding: 0 8px; }
  .switch .past a { color: var(--moxi-text); }
  .pick { display: none; margin: 0 0 8px; padding: 0 2px; color: var(--moxi-text-dim); font-size: 13px; }
  .pick summary { cursor: pointer; color: var(--moxi-text); padding: 4px 0; overflow-wrap: anywhere; }
  .pick ul { list-style: none; margin: 4px 0 0; padding: 4px; max-height: 40vh; overflow: auto;
             border: 1px solid var(--moxi-border); border-radius: var(--moxi-radius); background: var(--moxi-bg); }
  .pick .choice { display: block; padding: 5px 8px; border-radius: var(--moxi-radius); overflow-wrap: anywhere; }
  .pick a.choice { text-decoration: none; }
  .pick a.choice:hover { text-decoration: underline; }
  .pick .choice[aria-current="page"] { background: var(--moxi-bg-sunken); }
  .pick .ask { display: block; margin-top: 4px; }
  .crumb { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 12px; min-width: 0; padding: 0 2px;
           color: var(--moxi-text-dim); }
  .crumb .c { flex: 1 1 auto; min-width: 0; overflow-wrap: anywhere; }
  .crumb .sep { margin: 0 9px; }
  .crumb .nm { color: var(--moxi-text); font-weight: 600; }
  .crumb .wh { margin-left: 8px; font-size: 13px; }
  .crumb .acts { display: flex; flex: none; flex-wrap: wrap; align-items: baseline; gap: 4px 12px; }
  .crumb a, .crumb button, .tools button { flex: none; padding: 0; border: 0; border-radius: 0; background: none;
                                           color: inherit; font: inherit; text-decoration: none; cursor: pointer; }
  .crumb button:hover:not(:disabled), .tools button:hover:not(:disabled) { background: none; }
  .crumb a { color: var(--moxi-text); }
  .crumb button.qbtn { padding: 0 9px; border: 1px solid var(--moxi-border-strong); border-radius: 12px;
                       color: var(--moxi-text); }
  .qbtn b { font-variant-numeric: tabular-nums; }
  .pane section.qpane, .pane section.qgroup { margin-top: 0; }
  .qpane { display: grid; gap: 10px; }
  .qpane .qbar { display: flex; flex-wrap: wrap; gap: 4px 12px; align-items: baseline; }
  .qpane h2 { flex: 1 1 auto; margin: 0; font-size: 15px; }
  .qpane p { margin: 0; }
  .qgroup { display: grid; gap: 6px; padding-top: 10px; border-top: 1px solid var(--moxi-border); }
  .qgroup h3 { display: flex; flex-wrap: wrap; gap: 2px 10px; align-items: baseline; margin: 0; font-size: 14px; }
  .qgroup .sl { color: var(--moxi-text-dim); font-size: 13px; font-weight: normal; }
  .qgroup a { margin-left: auto; font-size: 13px; font-weight: normal; }
  .facts { display: grid; grid-template-columns: max-content minmax(0, 1fr); gap: 1px 12px; margin: 6px 0 0; padding: 0 2px;
           font-size: 13px; line-height: 18px; }
  .facts dt { color: var(--moxi-text-dim); font-size: inherit; }
  .facts dd { margin: 0; min-width: 0; overflow-wrap: anywhere; }
  .kept { margin: 4px 0 0; padding: 0 2px; min-width: 0; overflow-wrap: anywhere; }
  .d { color: var(--moxi-text-dim); }
  .tools { display: flex; flex-wrap: wrap; align-items: baseline; gap: 2px 16px; margin-top: 4px; padding: 0 2px;
           font-size: 13px; line-height: 18px; color: var(--moxi-text-dim); }
  .tools .resume { display: flex; flex-wrap: wrap; gap: 2px 8px; align-items: baseline; min-width: 0; }
  .tools .resume code { color: var(--moxi-text); }
  .tools button { text-decoration: underline; text-underline-offset: 2px; }
  .st.dim { color: var(--moxi-text-dim); }
  section { margin-top: 16px; }
  section[data-part="window"], section[data-state="refused"], section[data-state="failed"] {
    border-left: 1px solid var(--moxi-border); }
  .problem, a, button.link { color: var(--moxi-text); }
  .warn { color: var(--moxi-text-dim); }
  .msg[data-role="user"] { border-left-color: var(--moxi-border-strong); }
  .line.result[data-error="true"], .word { color: var(--moxi-text); }
  .rule[data-marker="compaction"], .rule[data-marker="turn_aborted"], .rule[data-marker="rollback"],
  .rule[data-marker="synthetic"] { color: var(--moxi-text-dim); }
  .thread { gap: 8px; }
  .thread > li { border-radius: var(--moxi-radius); }
  .thread > li.fresh { animation: fresh 2.4s ease-out; }
  @keyframes fresh { from { background-color: var(--moxi-accent-soft); } to { background-color: transparent; } }
  @media (prefers-reduced-motion: reduce) { .thread > li.fresh { animation: none; } }
  .msg[data-role="you"] { border-left-color: var(--moxi-border-strong); }
  .msg .t, .mini .t, .card-head .t { color: var(--moxi-text-dim); font-weight: normal; white-space: nowrap; }
  .tools { padding-left: 11px; font-size: var(--moxi-font-size-sm); }
  .tools > .fold { color: var(--moxi-text-dim); }
  .tools > ol { margin-top: 4px; }
  .tools > ol[hidden] { display: none; }
  .mk { flex: none; display: inline-block; width: 9px; height: 9px; background: var(--kc); }
  .mk[data-m="mail"] { border-radius: 2px; }
  .mk[data-m="foryou"] { border-radius: 50%; }
  .mk[data-m="round"] { transform: rotate(45deg) scale(0.82); }
  .mk[data-m="hook"] { width: 5px; height: 11px; border-radius: 1px; }
  .mk[data-m="bg"] { background: none; border: 2px solid var(--kc); border-radius: 50%; }
  .mini { display: flex; gap: 8px; align-items: center; min-width: 0; padding: 0 4px 0 10px; font-size: 13px;
          line-height: 20px; color: var(--moxi-text-dim); }
  .mini .kl { color: var(--kc); font-weight: 600; white-space: nowrap; }
  .mini .tx { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--moxi-text); }
  .card { border: 1px solid var(--kc); border-radius: var(--moxi-radius); background: var(--moxi-bg); font-size: 13px; }
  .card-head { display: grid; grid-template-columns: 8.4em minmax(0, 1fr) auto; gap: 10px; align-items: baseline; width: 100%;
               padding: 5px 10px; border: 0; border-radius: var(--moxi-radius); background: none; color: var(--moxi-text);
               text-align: left; }
  .card-head .k { display: inline-flex; gap: 7px; align-items: center; color: var(--kc); font-weight: 600; white-space: nowrap; }
  .card-head .ar { width: 0.8em; color: var(--moxi-text-dim); font-weight: normal; }
  .card-head .sum { min-width: 0; overflow-wrap: anywhere; }
  .card-body { display: grid; gap: 6px; min-width: 0; padding: 4px 10px 10px calc(8.4em + 20px); }
  .card-body pre.box, .card-body .box { margin: 0; padding: 6px 8px; border-radius: var(--moxi-radius); background: var(--moxi-bg-sunken);
                                        white-space: pre-wrap; overflow-wrap: anywhere; font-family: var(--moxi-font-mono);
                                        font-size: var(--moxi-font-size-sm); max-height: 24em; overflow: auto; }
  .card-body .inj { gap: 4px; }
  .card-body summary { cursor: pointer; }
  ${unsafeCSS(KINDS.map((kind) => `[data-kind="${kind}"] { --kc: ${KIND_COLOURS[kind]}; }`).join("\n"))}
  .acts { margin-top: 10px; padding: 0 2px 10px; border-bottom: 1px solid var(--moxi-border); font-size: 13px; line-height: 20px; }
  .acts .row1 { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
  .acts .lbl0 { margin-right: 2px; color: var(--moxi-text-dim); }
  .kchip { display: inline-flex; gap: 6px; align-items: center; padding: 0 10px; border: 1px solid var(--moxi-border);
           border-radius: 14px; background: var(--moxi-bg); white-space: nowrap; }
  .kchip .lbl { color: var(--kc); font-weight: 600; }
  .kchip .c, .kchip .lv { color: var(--moxi-text-dim); font-variant-numeric: tabular-nums; }
  .kchip .lv { font-size: 12px; }
  .kchip[data-level="hidden"] .lbl { color: var(--moxi-text-dim); text-decoration: line-through; }
  .kchip[data-level="hidden"] .mk { opacity: 0.45; }
  .acts .row1 .end { display: inline-flex; flex-wrap: wrap; gap: 2px 14px; margin-left: auto; }
  .acts .row1 .end button { font-size: 13px; }
  .levels { display: grid; gap: 4px; margin-top: 8px; padding: 8px 10px; border: 1px solid var(--moxi-border);
            border-radius: var(--moxi-radius); background: var(--moxi-bg-sunken); }
  .lvrow { display: flex; flex-wrap: wrap; gap: 4px 10px; align-items: center; min-width: 0; }
  .lvrow .nm { display: inline-flex; gap: 7px; align-items: center; width: 10.5em; }
  .lvrow .nm .kl { color: var(--kc); font-weight: 600; }
  .lvrow .nm .c { color: var(--moxi-text-dim); font-variant-numeric: tabular-nums; }
  .lvrow moxi-ui-switch { font-size: 12px; }
  .lvrow .only { padding: 0 9px; border-color: var(--moxi-border); background: var(--moxi-bg); font-size: 12px; line-height: 22px; }
  .levels .note { margin-top: 2px; }
  .strip { display: flex; flex-wrap: wrap; gap: 0 4px; align-items: baseline; }
  .strip button { padding: 0 6px; margin-left: -6px; margin-right: 6px; border: 0; border-radius: var(--moxi-radius);
                  background: none; color: var(--moxi-text); font: inherit; cursor: pointer; }
  .strip button b { font-variant-numeric: tabular-nums; }
  .strip button.bump { animation: fresh 2.6s ease-out; }
  .thread > li.flash { outline: 2px solid var(--moxi-accent); outline-offset: 2px; }
  .working { margin: 8px 0 0; padding-left: 2px; color: var(--moxi-text-dim); font-size: 13px; }
  .dock { position: sticky; bottom: 0; z-index: 3; display: grid; gap: 8px; margin-top: 12px;
          padding: 8px 0 max(12px, env(safe-area-inset-bottom, 0px)); border-top: 1px solid var(--moxi-border);
          background: var(--moxi-bg); }
  .dock .placed { min-width: 0; }
  .ans { margin: 0; border: 1px solid var(--moxi-border-strong); border-radius: var(--moxi-radius); font-size: 13px; }
  .ans .ah { display: flex; flex-wrap: wrap; gap: 4px 10px; align-items: baseline; padding: 6px 10px; }
  .ans .ah .lead { font-weight: 600; }
  .ans .ah button { margin-left: auto; font-size: 13px; }
  .ans .ab { display: grid; gap: 8px; max-height: 36vh; overflow-y: auto; padding: 0 10px 10px; }
  .ans .ab[hidden] { display: none; }
  .bgstrip { display: flex; gap: 6px; align-items: center; min-width: 0; overflow-x: auto; font-size: 13px; }
  .bgstrip .lbl { display: inline-flex; gap: 6px; align-items: center; color: var(--kc); font-weight: 600; white-space: nowrap; }
  .bgstrip .chip { flex: none; display: flex; gap: 6px; align-items: baseline; padding: 0 10px; border: 1px solid var(--moxi-border);
                   border-radius: 14px; white-space: nowrap; }
  .bgstrip button.chip { color: var(--moxi-text); background: var(--moxi-bg); font: inherit; line-height: 22px; cursor: pointer; }
  .bgstrip .chip .kind { color: var(--moxi-text-dim); }
  .bgstrip .chip .st { font-weight: 600; }
  .shpane { display: grid; gap: 10px; }
  .shpane .qbar { display: flex; flex-wrap: wrap; gap: 4px 12px; align-items: baseline; }
  .shpane h2 { flex: 1 1 auto; margin: 0; font-size: 15px; }
  .shpane .facts { margin: 0; }
  .shpane pre { margin: 0; white-space: pre-wrap; overflow-wrap: anywhere; font-family: var(--moxi-font-mono);
                font-size: var(--moxi-font-size-sm); }
  .shpane .out { display: grid; gap: 4px; min-width: 0; }
  .shpane .out p { margin: 0; }
  .shpane pre.tail { padding: 6px 8px; border-radius: var(--moxi-radius); background: var(--moxi-bg-sunken);
                     white-space: pre; overflow: auto; max-height: 60vh; tab-size: 8; }
  @media (prefers-reduced-motion: reduce) { .strip button.bump { animation: none; } }
  @media (max-width: 899px) {
    .frame[data-switch] { display: block; }
    .frame[data-switch] .switch { display: none; }
    .frame[data-switch] .pick { display: block; }
  }
  @media (max-width: 720px) {
    .card-head { grid-template-columns: minmax(0, 1fr) auto; }
    .card-head .k { grid-column: 1 / -1; }
    .card-body { padding-left: 10px; }
  }
`];

/** How long a sender whose count rose stays tinted, in milliseconds. */
const BUMP_MS = 2600;

/** Whether the page reads turns: where it is installed, at the desk (turns' routes are
 * not the gateway's). */
const readsTurns = (): boolean => installed("turns") && !gateway();

/** Whether the page reads the hook results turns keeps for `target`'s session: an OpenCode
 * session's (whose store marks no refusal), where turns is read and offers its page. */
const readsKept = (target: Target): boolean =>
  target.harness === "opencode" && target.agent === null && readsTurns()
  && components("turns").some((one) => one.place === "page");

/** The levels kept in the browser's storage, or the defaults where it holds none or
 * can't be read. */
function readLevels(): Record<Kind, Level> {
  try {
    return parseLevels(window.localStorage.getItem(LEVELS_ITEM));
  } catch {
    return parseLevels(null);
  }
}

/** Keeps `levels` in the browser's storage, where it can. */
function keepLevels(levels: Readonly<Record<Kind, Level>>): void {
  try {
    window.localStorage.setItem(LEVELS_ITEM, JSON.stringify(levels));
  } catch {
    // The levels hold for this page; the next one starts from the defaults.
  }
}

/** What a read gave: its value, or null where its module is not installed, it has not
 * answered yet, or its last read failed (a failed read drops what it showed). */
type Kept<V> = V | null;

/** What the reading pane holds: a subagent's transcript, the one answer place, or a
 * background shell, by its key. */
type Pane = { kind: "agent"; target: Target } | { kind: "questions" } | { kind: "shell"; key: string };

/** Whether `module` is installed and offers the block `name`. */
const offers = (module: string, name: string): boolean =>
  installed(module) && components(module).some((one) => one.name === name);

/** The pane's width beside the thread at the desk, in px. */
const PANE_WIDTH_PX = 540;

export class SessionThread extends SessionView {
  static styles = STYLES;

  static properties = {
    askRows: { attribute: false },
    route: { type: String },
    turnsSessions: { attribute: false },
  };

  askRows: ReadonlyMap<string, WaitingAsk> | null = null;
  turnsSessions: DeskSessions | null = null;
  refreshTurns?: () => void;
  reportLaunches?: (launches: readonly Launch[]) => void;
  route = "";

  /** The route last given, and the session's own route it opened (a Claude Code
   * subagent's route opens its parent's). */
  #routeSeen: string | null = null;
  #loadedFor: string | null = null;
  /** What the reading pane holds: a subagent's transcript or the one answer place; null
   * while it is closed. */
  #pane: Pane | null = null;
  /** The control that opened the pane, which gets the focus back when it closes. */
  #paneFrom: Element | null = null;
  /** The list keys taken while the pane is open: Escape closes it. */
  #keys: ListKeys | null = null;
  /** sessions' answer for the one session the route names: its row and its facts. */
  #head: Feed<SessionAnswer> | null = null;
  #details = false;
  #byHand: { route: string; yes: boolean } | null = null;
  /** Whether launcher can resume this session now, and the last read asked for it. */
  #resumable: { route: string; yes: boolean } | null = null;
  #resumeAsked = 0;
  #spans: Kept<Span[]> = null;
  #running: Kept<Launch[]> = null;
  #clocks: Kept<Clocks> = null;
  #usage: Kept<UsageFacts> = null;
  /** The session id launcher's state component was placed for. */
  #stateFor: string | null = null;
  #copied: string | null = null;
  #stops: (() => void)[] = [];
  #timer: ReturnType<typeof setInterval> | undefined;
  /** comms' addresses for the operator, and its mail for each span of the session's name
   * in the records' span; rounds' read of each such span. */
  #operators: Kept<string[]> = null;
  #mail: Kept<{ span: Span; messages: Mail[] }[]> = null;
  #named: Kept<{ span: Span; named: Named }[]> = null;
  /** The oldest record's time the mail was last read back to. */
  #activityFrom: number | null = null;
  /** turns' kept hook results for the session, the oldest record's time they were last read
   * back to, and the reads made. */
  #kept: Kept<KeptHook[]> = null;
  #keptFrom: number | null = null;
  #keptReads = 0;
  /** Whether the records are drawn as the thread (a session the list holds). */
  #threading = false;
  /** The cards opened or closed by hand, by key. */
  #cards = new Map<string, boolean>();
  /** The keys of the items drawn so far; null before the thread's first drawing. */
  #seen: Set<string> | null = null;
  /** The oldest record's time at the thread's first drawing: an item older than it was
   * brought in by `Earlier`, and is not tinted as new. */
  #tintFrom: number | null = null;
  /** Whether comms' mail and rounds' read have been drawn in the thread yet: what a read
   * brings the first time it answers was there before the page opened, and is not new. */
  #drawn = { mail: false, rounds: false, kept: false };
  /** The name the agent's replies are drawn under. */
  #agentName: string | null = null;
  /** How many items of each kind the thread drawn last holds; null when it drew none. */
  #counts: Record<Kind, number> | null = null;
  /** The level each kind is drawn at, one set for every session, kept in the browser. */
  #levels: Record<Kind, Level> = readLevels();
  /** turns' session for the route's session, and the turn it was last seen at. */
  #live: Kept<LiveSession> = null;
  #turn: string | null = null;
  /** comms' roster as last read, and its count of who mailed the name. */
  #roster: Kept<unknown> = null;
  #senders: Kept<Senders> = null;
  /** The senders whose count rose, each until when it is tinted (ms). */
  #bumped = new Map<string, number>();
  #mailReads = 0;
  #roundReads = 0;
  #senderReads = 0;
  /** The mail read under way, which a press on a sender waits for. */
  #mailRead: Promise<void> = Promise.resolve();
  /** Whether the dock's answers are unfolded; null until first drawn. */
  #answersOpen: boolean | null = null;
  /** Whether the `Levels` row is open; null until first drawn. */
  #levelsOpen: boolean | null = null;
  /** turns' sessions as last read, for the switcher's rows. */
  #liveAll: Kept<Live> = null;
  /** Each running session's open questions, by session id (a session whose reads failed,
   * or which holds no name now, has none), and the ids they were read for. */
  #asked: Kept<Map<string, Asked>> = null;
  #questionsFor = "";
  #questionReads = 0;
  /** sessions' shells for the session, and turns' live tails of its running Codex shells. */
  #shells: Kept<Shells> = null;
  /** Whether the last read of an older session's shells left some unread. */
  #shellsUnread = false;
  #tails: Kept<Map<string, LiveTail>> = null;
  #shellReads = 0;
  #shellReading = 0;
  #shellsLanded = 0;
  #tailsLanded = 0;
  /** The keys of the shells that read running, as last drawn. */
  #runningShells = new Set<string>();
  /** The shell ids turns listed for the session at its last read. */
  #listedShells = "";
  /** The 2 s reads while the pane is open on a running shell. */
  #shellTimer: ReturnType<typeof setInterval> | undefined;
  /** A press down on one of the page's buttons, links or switch segments that hasn't come
   * up: the element, the pointer, and the box it went down on. */
  #press: { element: HTMLElement; pointer: number; box: DOMRect } | null = null;

  connectedCallback(): void {
    super.connectedCallback();
    this.addEventListener("pointerdown", this.#down);
    if (installed("launcher")) {
      this.#stops.push(subscribe("launcher", RUNNING_TOPIC, (data) => {
        const launches = launchesOf({ status: 200, data });
        if (launches !== null) this.#setRunning(launches);
      }));
    }
    if (installed("cache")) {
      this.#stops.push(subscribe("cache", CLOCKS_TOPIC, (data) => {
        this.#clocks = clocksTopic(this.#clocks, data);
        this.requestUpdate();
      }));
    }
    if (installed("comms")) {
      this.#stops.push(subscribe("comms", ROSTER_TOPIC, (data) => this.#takeRoster(data, true)));
    }
    if (installed("rounds")) {
      this.#stops.push(subscribe("rounds", "rounds", () => {
        void this.#readRounds();
        void this.#readQuestions();
      }));
    }
    this.#timer = setInterval(() => {
      if (document.visibilityState === "visible") this.refreshSession();
    }, EVERY_MS);
  }

  disconnectedCallback(): void {
    super.disconnectedCallback();
    this.removeEventListener("pointerdown", this.#down);
    this.#endPress();
    for (const stop of this.#stops) stop();
    this.#stops = [];
    clearInterval(this.#timer);
    clearInterval(this.#shellTimer);
    this.#shellTimer = undefined;
    this.#head?.close();
    this.#head = null;
    this.#keys?.stop();
    this.#keys = null;
  }

  #down = (event: PointerEvent): void => {
    this.#endPress();
    if (event.button !== 0 || !event.isPrimary) return;
    const element = event.composedPath().find((one): one is HTMLElement =>
      one instanceof HTMLElement && one.getRootNode() === this.renderRoot && one.matches("button, a[href], moxi-ui-segment"));
    if (element === undefined || element.matches(":disabled")) return;
    this.#press = { element, pointer: event.pointerId, box: element.getBoundingClientRect() };
    addEventListener("pointerup", this.#up, { capture: true });
    addEventListener("pointercancel", this.#up, { capture: true });
  };

  /** A press came up. On what it went down on, the browser's click that follows acts. Off
   * it, the page clicks it itself when the pointer came up inside the box the press went
   * down on and the element is still drawn. */
  #up = (event: PointerEvent): void => {
    const press = this.#press;
    if (press === null || event.pointerId !== press.pointer) return;
    this.#endPress();
    if (event.type !== "pointerup" || !press.element.isConnected || event.composedPath().includes(press.element)) return;
    const { left, right, top, bottom } = press.box;
    if (event.clientX < left || event.clientX > right || event.clientY < top || event.clientY > bottom) return;
    press.element.click();
  };

  #endPress(): void {
    this.#press = null;
    removeEventListener("pointerup", this.#up, { capture: true });
    removeEventListener("pointercancel", this.#up, { capture: true });
  }

  protected willUpdate(changed: PropertyValues<this>): void {
    const sessions = this.turnsSessions;
    const live = sessions?.read?.value ?? null;
    if (this.route === this.#routeSeen) {
      if (changed.has("turnsSessions")) this.#takeLive(live, sessions?.follow === true);
      return;
    }
    this.#routeSeen = this.route;
    this.renderRoot.querySelector<HTMLDetailsElement>(".pick details")?.removeAttribute("open");
    const route = parseRoute(this.route);
    const shown = route.view === "session" ? route.target : null;
    // A Claude Code subagent's route opens its parent session's page with the pane on it.
    const agent = shown !== null && shown.agent !== null ? shown : null;
    const target = agent !== null ? { ...agent, agent: null } : shown;
    const key = target !== null ? routeOf(target) : this.route;
    if (key === this.#loadedFor) {
      if (agent !== null) this.#pane = { kind: "agent", target: agent };
      else if (this.#pane?.kind === "agent") this.#pane = null;
      if (changed.has("turnsSessions")) this.#takeLive(live, sessions?.follow === true);
      return;
    }
    this.#loadedFor = key;
    this.#pane = agent !== null ? { kind: "agent", target: agent } : null;
    this.#paneFrom = null;
    this.#head?.close();
    this.#head = null;
    this.#details = false;
    this.#spans = null;
    this.#usage = null;
    this.#operators = this.#mail = this.#named = null;
    this.#live = this.#roster = this.#senders = null;
    this.#turn = null;
    this.#shells = this.#tails = null;
    this.#shellsUnread = false;
    this.#shellReads += 1;
    this.#shellReading = 0;
    this.#shellsLanded = this.#tailsLanded = this.#shellReads;
    this.#runningShells = new Set();
    this.#listedShells = "";
    this.#bumped = new Map();
    this.#activityFrom = null;
    this.#kept = null;
    this.#keptFrom = null;
    this.#keptReads += 1;
    this.#mailReads += 1;
    this.#roundReads += 1;
    this.#senderReads += 1;
    this.#cards = new Map();
    this.#seen = null;
    this.#tintFrom = null;
    this.#drawn = { mail: false, rounds: false, kept: false };
    const path = target !== null ? headPath(target) : null;
    const olderPath = target !== null ? headPath(target, true) : null;
    if (path !== null) {
      this.#head = new Feed<SessionAnswer>(() => api("sessions", this.isOlder && olderPath !== null ? olderPath : path),
                                           parseSession, () => this.requestUpdate());
    }
    this.#byHand = null;
    if (path !== null && target !== null && target.harness === "claude" && installed("launcher")) {
      void this.#readLaunched(key, target.session);
    }
    this.#resumable = null;
    if (path !== null && target !== null) void this.#readResumable(key, target.session);
    this.openSession(target);
    this.#takeLive(live, false);
  }

  /** sessions' own page reads older sessions: the view asks once more with their key. */
  protected get asksOlder(): boolean {
    return true;
  }

  /** The session is an older one: its facts and its shells are read again with the key. */
  protected olderFound(): void {
    super.olderFound();
    void this.#head?.refresh();
    void this.#readShells();
  }

  /** Whether the page still shows the session it shows now, for a read made now. */
  #still(): () => boolean {
    const key = this.#loadedFor;
    return () => this.isConnected && this.#loadedFor === key;
  }

  /** Reads the session's routes again, and every other module's read for it. */
  protected refreshSession(): void {
    super.refreshSession();
    void this.#head?.refresh();
    const target = this.target;
    if (target === null || target.agent !== null) return;
    const still = this.#still();
    if (this.#loadedFor !== null) void this.#readResumable(this.#loadedFor, target.session);
    if (installed("comms")) {
      void this.#readName();
      void api("comms", ROSTER_PATH).then((answer) => {
        if (still()) this.#takeRoster(answer.status === 200 ? answer.data : null, false);
      });
    }
    if (installed("usage")) {
      void api("usage", usagePath(target.harness, target.session)).then((answer) => {
        if (!still()) return;
        this.#usage = answer.status === 200 ? parseUsage(answer.data) : null;
        this.requestUpdate();
      });
    }
    if (installed("launcher")) {
      void api("launcher", RUNNING_PATH).then((answer) => {
        if (!still()) return;
        this.#setRunning(launchesOf(answer), true);
      });
    }
    if (installed("cache")) {
      void api("cache", CLOCKS_PATH).then((answer) => {
        if (!still()) return;
        this.#clocks = clocksRead(answer, Date.now() / 1000);
        this.requestUpdate();
      });
    }
    this.refreshTurns?.();
    void this.#readShells();
    void this.#readKept();
  }

  /** Reads sessions' shells for a Claude Code or Codex session, then, for a session that
   * offers `shells` with a shell that reads running, turns' live tails. A read that fails drops what it
   * gave; a slow read still lands unless a newer read has already landed. */
  async #readShells(): Promise<void> {
    const target = this.target;
    const read = ++this.#shellReads;
    if (target === null || target.agent !== null || !SHELL_HARNESSES.includes(target.harness)) {
      this.#shells = this.#tails = null;
      this.#shellsLanded = this.#tailsLanded = read;
      return;
    }
    const still = this.#still();
    this.#shellReading = read;
    try {
      const older = this.isOlder;
      const answer = await api("sessions", shellsPath(target.harness, target.session, older));
      if (!still() || read <= this.#shellsLanded) return;
      this.#shellsLanded = read;
      this.#shells = answer.status === 200 ? parseShells(answer.data) : null;
      this.#shellsUnread = older && shellsUnread(answer.status, this.#shells);
      this.requestUpdate();
      const running = runningKeys(this.#shells?.entries ?? [], this.#live);
      if (!tailsLive(this.#live) || !readsTurns() || running.size === 0) {
        if (read > this.#tailsLanded) {
          this.#tailsLanded = read;
          this.#tails = null;
        }
        return;
      }
      const live = await api("turns", shellsPath(target.harness, target.session));
      if (!still() || read <= this.#tailsLanded) return;
      this.#tailsLanded = read;
      this.#tails = live.status === 200 ? parseLiveTails(live.data) : null;
      this.requestUpdate();
    } finally {
      if (this.#shellReading === read) this.#shellReading = 0;
    }
  }

  /** Reads the names comms bound to the session, then everything that hangs on them. */
  async #readName(): Promise<void> {
    const target = this.target;
    if (target === null || target.agent !== null || !installed("comms")) return;
    const still = this.#still();
    const answer = await api("comms", nameOfPath(target.session));
    if (!still()) return;
    this.#spans = answer.status === 200 ? parseSpans(answer.data) : null;
    void this.#readMail();
    void this.#readRounds();
    void this.#readSenders();
    this.requestUpdate();
  }

  /** What turns says of the session now. A turn's start or end, seen on turns' topic,
   * reads the session's records and head again, comms' mail and senders for its name,
   * since a turn's end is when the mail the agent sent in it is complete, and the hook
   * results turns kept for it. */
  #takeLive(live: Live | null, follow: boolean): void {
    const target = this.target;
    if (target === null || target.agent !== null) return;
    const session = live !== null ? liveOf(live, target.session) : null;
    const mark = turnMark(session);
    this.#liveAll = live;
    const moved = follow && this.#turn !== null && mark !== null && mark !== this.#turn;
    const listed = (session?.agents?.entries ?? []).filter((agent) => agent.kind === "shell").map((agent) => agent.id).sort().join(" ");
    const shellsMoved = follow && listed !== this.#listedShells;
    this.#live = session;
    this.#turn = mark;
    this.#listedShells = listed;
    if (moved) {
      super.refreshSession();
      void this.#head?.refresh();
      void this.#readMail();
      void this.#readSenders();
      void this.#readKept();
    }
    if (moved || shellsMoved) void this.#readShells();
    this.requestUpdate();
  }

  /** comms' roster, read or from its topic. On the topic, a change to the name's row reads
   * the session's names again, and a change to the mail waiting for it its mail and senders. */
  #takeRoster(data: unknown, follow: boolean): void {
    const name = this.#spans?.[0]?.qualified ?? null;
    const before = name !== null && this.#roster !== null ? rosteredOf(this.#roster, name) : null;
    this.#roster = data;
    this.requestUpdate();
    if (!follow || name === null || before === null) return;
    const after = rosteredOf(data, name);
    if (after === null) return;
    if (after.session !== before.session) void this.#readName();
    else if (after.waiting !== before.waiting) {
      void this.#readMail();
      void this.#readSenders();
    }
  }

  protected loaded(): void {
    const from = loadedFrom(this.loadedRows);
    if (from === null) return;
    if (this.#keptFrom === null || from < this.#keptFrom) void this.#readKept();
    if (!this.#spans?.length) return;
    if (this.#activityFrom === null || from < this.#activityFrom) void this.#readMail();
  }

  /** Reads the hook results turns kept for the session since its oldest record read, which
   * is the start of the oldest turn read; an OpenCode child session's by its own id. Where
   * the page doesn't read them, or before any record is read, there are none; a read that
   * fails drops only these. */
  async #readKept(): Promise<void> {
    const target = this.target;
    const from = loadedFrom(this.loadedRows);
    const read = ++this.#keptReads;
    if (target === null || !readsKept(target) || from === null) {
      this.#kept = null;
      this.#keptFrom = null;
      return;
    }
    this.#keptFrom = from;
    const still = this.#still();
    const answer = await api("turns", hooksPath(target.harness, target.session, from));
    if (!still() || this.#keptReads !== read) return;
    this.#kept = answer.status === 200 ? parseKept(answer.data) : null;
    this.requestUpdate();
  }

  /** Reads comms' mail for each span the session held its name in, back to the oldest
   * record read. A session with no name has none; where every read fails, the mail is
   * left out, never counted as none. */
  #readMail(): Promise<void> {
    this.#mailRead = this.#mailFor();
    return this.#mailRead;
  }

  async #mailFor(): Promise<void> {
    const spans = this.#spans;
    const from = loadedFrom(this.loadedRows);
    const read = ++this.#mailReads;
    if (spans === null || spans.length === 0 || from === null || !installed("comms")) {
      this.#operators = this.#mail = null;
      this.#activityFrom = null;
      return;
    }
    this.#activityFrom = from;
    const key = this.#loadedFor;
    const still = (): boolean => this.isConnected && this.#loadedFor === key && this.#mailReads === read;
    const reads = spans.flatMap((span) => {
      const bounds = spanBounds(span, from);
      return bounds !== null ? [{ span, bounds }] : [];
    });
    const since = new Map<string, number>();
    for (const { span, bounds } of reads) {
      since.set(span.qualified, Math.min(since.get(span.qualified) ?? Infinity, bounds.since));
    }
    const [state, ...found] = await Promise.all([
      api("comms", MAIL_STATE_PATH),
      ...[...since].map(([name, at]) => this.#mailOf(name, at)),
    ]);
    if (!still()) return;
    const names = [...since.keys()];
    this.#operators = state.status === 200 ? parseOperators(state.data) : null;
    const kept = reads.flatMap(({ span }) => {
      const messages = found[names.indexOf(span.qualified)];
      return messages !== null ? [{ span, messages }] : [];
    });
    // Mail no read brought back is not none: with every read failed it is left out.
    this.#mail = this.#operators === null || (reads.length > 0 && kept.length === 0) ? null : kept;
    this.requestUpdate();
  }

  /** Reads rounds' events and open questions for each span the session held its name in,
   * the whole span: the thread draws those inside the records read, and `Now` and the dock
   * count every open question. Where every span's read fails, rounds is left out. */
  async #readRounds(): Promise<void> {
    const spans = this.#spans;
    const read = ++this.#roundReads;
    if (spans === null || spans.length === 0 || !installed("rounds")) {
      this.#named = null;
      return;
    }
    const still = this.#still();
    const answers = await Promise.all(spans.map((span) => api("rounds", namedPath(span.qualified, span.from, span.until))));
    if (!still() || this.#roundReads !== read) return;
    const kept = spans.flatMap((span, index) => {
      const answer = answers[index];
      const named = answer.status === 200 ? parseNamed(answer.data) : null;
      return named !== null ? [{ span, named }] : [];
    });
    // With every span's read failed, rounds said nothing, which is not no rounds.
    this.#named = kept.length ? kept : null;
    this.requestUpdate();
  }

  /** Reads who mailed the name in the newest span, and tints a sender whose count rose. */
  async #readSenders(): Promise<void> {
    const span = this.#spans?.[0] ?? null;
    const read = ++this.#senderReads;
    if (span === null || !installed("comms")) {
      this.#senders = null;
      return;
    }
    const still = this.#still();
    const answer = await api("comms", sendersPath(span));
    if (!still() || this.#senderReads !== read) return;
    const after = answer.status === 200 ? parseSenders(answer.data) : null;
    if (after !== null) {
      const until = Date.now() + BUMP_MS;
      for (const name of risen(this.#senders, after)) this.#bumped.set(name, until);
      if (this.#bumped.size) setTimeout(() => this.requestUpdate(), BUMP_MS + 50);
    }
    this.#senders = after;
    this.requestUpdate();
  }

  /** Every message by or to `name` back to `since`, oldest first, paged through comms'
   * thread at most `MAIL_PAGES` deep; null when a read fails. */
  async #mailOf(name: string, since: number): Promise<Mail[] | null> {
    const all: Mail[] = [];
    let before: string | null = null;
    for (let page = 0; page < MAIL_PAGES; page += 1) {
      const answer = await api("comms", mailPath(name, before));
      const value = answer.status === 200 ? parseMailPage(answer.data) : null;
      if (value === null) return null;
      all.unshift(...value.messages);
      const oldest = value.messages[0];
      if (!value.more || oldest === undefined || oldest.at < since) break;
      before = oldest.message_id;
    }
    return all;
  }

  /** Takes launcher's running launches; their questions are read again when `again`
   * says so (every read of the page) or the sessions running changed. */
  #setRunning(sessions: Launch[] | null, again = false): void {
    this.#running = sessions;
    this.reportLaunches?.(sessions ?? []);
    this.requestUpdate();
    if (again || this.#idsOf(sessions) !== this.#questionsFor) void this.#readQuestions();
  }

  #idsOf(sessions: readonly Launch[] | null): string {
    return (sessions ?? []).map((one) => one.session_id ?? "").join(" ");
  }

  /** Reads each running session's open questions: the name comms bound to it now, then
   * rounds' read of that name since the session took it. A session whose name read or
   * rounds' read fails, or which holds no name now, has none. A question that arrived
   * since the last read in another session than the one shown raises a toast at the desk,
   * whose `Show` opens the one answer place. */
  async #readQuestions(): Promise<void> {
    const launches = this.#running;
    const read = ++this.#questionReads;
    this.#questionsFor = this.#idsOf(launches);
    if (launches === null || !installed("comms") || !installed("rounds")) {
      this.#asked = null;
      return;
    }
    const ids = [...new Set(launches.flatMap((one) => (one.session_id !== null ? [one.session_id] : [])))];
    const found = await Promise.all(ids.map(async (id): Promise<[string, Asked] | null> => {
      const names = await api("comms", nameOfPath(id));
      const newest = names.status === 200 ? parseSpans(names.data)?.[0] ?? null : null;
      if (newest === null || newest.until !== null) return null;
      const answer = await api("rounds", namedPath(newest.qualified, newest.from, null));
      const named = answer.status === 200 ? parseNamed(answer.data) : null;
      return named !== null ? [id, { qualified: newest.qualified, since: newest.from, questions: named.questions }] : null;
    }));
    if (!this.isConnected || this.#questionReads !== read) return;
    const before = this.#asked;
    this.#asked = new Map(found.filter((one): one is [string, Asked] => one !== null));
    const target = this.target;
    if (target !== null && !gateway() && offers("rounds", "answers")) {
      for (const arrival of arrivals(before, this.#asked, launches, target)) {
        toast(askWords(arrival), { label: SHOW, run: () => this.#openPane({ kind: "questions" }, null) });
      }
    }
    this.requestUpdate();
  }

  async #readLaunched(route: string, session: string): Promise<void> {
    const answer = await api("launcher", statePath(session));
    if (!this.isConnected || this.#loadedFor !== route) return;
    this.#byHand = { route, yes: notLaunched(answer) };
    this.requestUpdate();
  }

  /** Whether launcher can resume `session` now. Home has no box on the phone. */
  async #readResumable(route: string, session: string): Promise<void> {
    if (!installed("launcher") || gateway()) return;
    const asked = (this.#resumeAsked += 1);
    const answer = await api("launcher", pastPath(session));
    if (!this.isConnected || this.#loadedFor !== route || asked !== this.#resumeAsked) return;
    this.#resumable = { route, yes: canResume(answer, session) };
    this.requestUpdate();
  }

  protected startLine(target: Target): string | null {
    const byHand = this.#byHand !== null && this.#byHand.route === this.#loadedFor && this.#byHand.yes;
    return startedLine(target, this.#head?.value ?? null, byHand, times);
  }

  /** A Claude Code subagent opens in the pane; a subagent its harness keeps as a session
   * of its own (a Codex thread, an OpenCode child) opens its own page. */
  protected pick(entry: EntryView): void {
    if (entry.target !== null && entry.target.agent !== null) this.#openPane({ kind: "agent", target: entry.target }, null);
    else navigate("sessions", entry.route + location.search);
  }

  // -- the reading pane ----------------------------------------------------------------------

  #frame(): FrameElement | null {
    return this.renderRoot.querySelector<FrameElement>("moxi-ui-frame");
  }

  /** Writes the page's address: the session's, or a Claude Code subagent's under it. */
  #address(route: string | null): void {
    if (route === null) return;
    try {
      setAddress("sessions", route + location.search);
    } catch {
      // The page is not the shown panel; its address is not its own to write.
    }
  }

  /** Opens the pane on `pane`, from the control `from`. A Claude Code subagent's pane has
   * its own address, so a reload or a link opens it again; closing gives the session's
   * address back. */
  #openPane(pane: Pane, from: Element | null): void {
    const was = this.#pane;
    this.#pane = pane;
    this.#paneFrom = from;
    if (pane.kind === "agent" && pane.target.agent !== null) this.#address(routeOf(pane.target));
    else if (was?.kind === "agent" && was.target.agent !== null) this.#address(this.#loadedFor);
    if (pane.kind === "shell") void this.#readShells();
    this.requestUpdate();
  }

  /** The frame asked to close the pane (its back link, Escape or `Close`). */
  #paneClosing(): void {
    const was = this.#pane;
    this.#pane = null;
    if (was?.kind === "agent" && was.target.agent !== null) this.#address(this.#loadedFor);
    this.requestUpdate();
  }

  /** Opens or closes the frame's pane as the page's pane says, and takes Escape while it
   * is open. */
  #syncPane(): void {
    const frame = this.#frame();
    const open = this.#pane !== null && frame !== null;
    if (frame !== null) {
      if (this.#pane !== null && (!frame.hasAttribute("open") || this.#paneFrom !== null)) frame.show(this.#paneFrom);
      else if (this.#pane === null && frame.hasAttribute("open")) frame.hide();
    }
    this.#paneFrom = null;
    this.toggleAttribute("data-pane", open);
    if (open && this.#keys === null) this.#keys = listKeys({ close: () => void this.#frame()?.requestClose() });
    if (!open && this.#keys !== null) {
      this.#keys.stop();
      this.#keys = null;
    }
  }

  /** What the pane shows. */
  #paneBody(pane: Pane) {
    if (pane.kind === "agent") {
      return keyed(routeOf(pane.target), html`<moxi-sessions-pane .opened=${pane.target} .older=${this.isOlder}
        .onClose=${() => void this.#frame()?.requestClose()}></moxi-sessions-pane>`);
    }
    if (pane.kind === "shell") return this.#shellPane(pane.key);
    return this.#questionsPane();
  }

  /** The shells that read running now: open, with turns listing the session (`shells.ts`). */
  #runningNow(): Set<string> {
    const target = this.target;
    return target !== null ? runningKeys(this.#shells?.entries ?? [], this.#live) : new Set();
  }

  /** The shell sessions lists under `key`; null where it lists none such now. */
  #shellOf(key: string): Shell | null {
    return this.#shells?.entries.find((one) => shellKey(one) === key) ?? null;
  }

  /** A background shell: its command whole as sessions keeps it, its description, folder,
   * times, exit and state, and the last of its output in a fixed-width block, stripped of
   * the terminal's escapes; `last 4 KB` beside it when that is not the whole output. For a
   * running Codex shell, turns' live tail stands in for sessions' where it is newer. On the
   * phone what the gateway redacts reads `(hidden)`. Nothing here stops it. */
  #shellPane(key: string) {
    const shell = this.#shellOf(key);
    const running = this.#runningShells.has(key);
    const close = html`<div class="qbar"><h2>Shell</h2><button type="button" data-action="close-pane"
      @click=${() => void this.#frame()?.requestClose()}>${CLOSE}</button></div>`;
    if (shell === null) return html`<section class="shpane" data-part="shell" aria-label="Shell">${close}</section>`;
    const hidden = gateway();
    const shown = (value: string | null): string | null => value ?? (hidden ? "(hidden)" : null);
    const command = shown(shell.command);
    const description = shown(shell.description);
    const tail = paneTail(shell, running ? this.#tails?.get(shell.id) ?? null : null, running);
    const output = shown(tail.tail);
    const state = shellStateWords(shell, running);
    return html`<section class="shpane" data-part="shell" data-shell=${shell.id} aria-label="Shell">${close}
      <dl class="facts">
        ${command !== null ? html`<dt>Command</dt><dd><pre data-line="command">${command}</pre></dd>` : nothing}
        ${description !== null ? html`<dt>About</dt><dd data-line="description">${description}</dd>` : nothing}
        ${shell.cwd !== null ? html`<dt>Folder</dt><dd data-line="cwd">${shell.cwd}</dd>` : nothing}
        ${shell.started_at !== null ? html`<dt>Started</dt><dd data-line="started">${times.moment(shell.started_at, { showSeconds: true })}</dd>` : nothing}
        ${shell.ended_at !== null ? html`<dt>Ended</dt><dd data-line="ended">${times.moment(shell.ended_at, { showSeconds: true })}</dd>` : nothing}
        ${shell.exit_code !== null ? html`<dt>Exit</dt><dd data-line="exit">${shell.exit_code}</dd>` : nothing}
        ${state !== null ? html`<dt>State</dt><dd data-line="state">${state}</dd>` : nothing}
        ${shell.agent !== null ? html`<dt>Subagent</dt><dd data-line="agent">${shell.agent}</dd>` : nothing}
      </dl>
      ${output !== null ? html`<div class="out"><p class="d" data-line="output">Output${tail.cut ? html` · <span
        data-line="cut">${LAST_4_KB}</span>` : nothing}${tail.at !== null ? ` · ${times.moment(tail.at, { showSeconds: true })}` : ""}</p>
        <pre class="tail" data-part="tail" data-live=${tail.live ? "true" : "false"} tabindex="0">${
          tail.tail !== null ? shownTail(output) : output}</pre></div>` : nothing}
    </section>`;
  }

  /** Reads the shells every 2 s while the pane is open on a running shell and the tab is
   * shown, skipping a tick while a read is already in flight; stops otherwise. */
  #syncShellReads(): void {
    const pane = this.#pane;
    const want = pane !== null && pane.kind === "shell" && this.#runningShells.has(pane.key);
    if (want && this.#shellTimer === undefined) {
      this.#shellTimer = setInterval(() => {
        if (document.visibilityState === "visible" && this.#shellReading === 0) void this.#readShells();
      }, SHELL_EVERY_MS);
    } else if (!want && this.#shellTimer !== undefined) {
      clearInterval(this.#shellTimer);
      this.#shellTimer = undefined;
    }
  }

  /** The `Questions N` button at the right of the head line, at the desk, opening the one
   * answer place; drawn where launcher's launches, comms' names and rounds' reads are, and
   * rounds offers its answers block. */
  #questionsButton() {
    if (gateway() || this.#asked === null || !offers("rounds", "answers")) return nothing;
    const count = openCount(this.#asked);
    const open = this.#pane?.kind === "questions";
    return html`<button type="button" class="qbtn" data-action="questions" aria-expanded=${open ? "true" : "false"}
      aria-label=${`${QUESTIONS_LABEL}, ${count} open`} @click=${(event: MouseEvent) => {
        if (open) void this.#frame()?.requestClose();
        else this.#openPane({ kind: "questions" }, event.currentTarget as Element);
      }}>${QUESTIONS_LABEL} <b>${count}</b></button>`;
  }

  /** The one answer place: rounds' answers block for each running session that holds an
   * open question, grouped by session, each with a link to its thread. Picks are rounds'
   * tray, shared with every answers block on the page. */
  #questionsPane() {
    const target = this.target;
    const asked = this.#asked;
    const groups = target !== null ? askGroups(this.#running, asked, target) : [];
    const iso = (at: number): string => new Date(at * 1000).toISOString(); // noqa: MX7 -- an attribute value for rounds' block
    return html`<section class="qpane" data-part="questions" aria-label=${QUESTIONS_TITLE}>
      <div class="qbar"><h2>${QUESTIONS_TITLE}</h2><button type="button" data-action="close-pane"
        @click=${() => void this.#frame()?.requestClose()}>${CLOSE}</button></div>
      <p class="d" data-line="questions">${questionsLine(asked !== null ? openCount(asked) : 0)}</p>
      ${repeat(groups, (group) => group.key, (group) => html`<section class="qgroup" data-session=${group.session}>
        <h3><span class="nm">${group.name}</span>${group.where !== null ? html`<span class="sl">${group.where}</span>` : nothing}${
          !group.current && group.route !== null ? html`<a href=${`/m/sessions/${group.route}${location.search}`}
            data-action="open-thread" @click=${(event: MouseEvent) => this.#go(event, group.route as string)}>${OPEN_THREAD}</a>`
          : nothing}</h3>
        <div class="placed" data-place="rounds:answers" data-attrs=${JSON.stringify({
          name: group.qualified, since: iso(group.since) })}></div>
      </section>`)}
    </section>`;
  }

  protected openParent(parent: Target): void {
    navigate("sessions", routeOf(parent) + location.search);
  }

  /** The running launch that holds the route's session, or null. */
  #launch(target: Target): Launch | null {
    return target.agent === null ? launchOf(this.#running, target.harness, target.session) : null;
  }

  protected updated(): void {
    this.#syncPane();
    this.#syncShellReads();
    this.#placeBlocks();
    this.toggleAttribute("data-switch", this.renderRoot.querySelector('.frame[data-switch]') !== null);
    if (components("launcher").some((one) => one.name === "state")) {
      for (const host of this.renderRoot.querySelectorAll<HTMLElement>('[data-part="row-state"]:not([data-placed])')) {
        host.dataset.placed = "true";
        void place(host, "launcher", "state", { session: host.dataset.session ?? "" });
      }
    }
    const target = this.target;
    const host = this.renderRoot.querySelector('[data-part="state"]');
    const launch = target !== null ? this.#launch(target) : null;
    const session = launch?.session_id ?? null;
    if (host === null || session === this.#stateFor) return;
    host.replaceChildren();
    this.#stateFor = session;
    if (session !== null) void place(host, "launcher", "state", { session });
  }

  /** Places each owner's block the thread holds a host for and has not placed yet. */
  #placeBlocks(): void {
    for (const host of this.renderRoot.querySelectorAll<HTMLElement>("[data-place]:not([data-placed])")) {
      host.dataset.placed = "true";
      const [module, name] = (host.dataset.place ?? "").split(":");
      let attrs: Record<string, string> = {};
      try {
        attrs = JSON.parse(host.dataset.attrs ?? "{}") as Record<string, string>;
      } catch {
        continue;
      }
      void place(host, module, name, attrs);
    }
  }

  // -- the thread ----------------------------------------------------------------------------

  /** The levels each kind is drawn at. */
  protected get levels(): Readonly<Record<Kind, Level>> {
    return this.#levels;
  }

  #setLevels(levels: Record<Kind, Level>): void {
    this.#levels = levels;
    keepLevels(levels);
    this.requestUpdate();
  }

  /** The thread's items as they stand, drawn or hidden. */
  #items(shown: Pages, rows: readonly Row[]): ThreadItem[] {
    return threadOf({
      rows, items: shown.items, atStart: shown.startLine !== null, startHooks: startHooksOf(this.#head?.value ?? null),
      kept: this.#kept, mail: this.#mail, operators: new Set(this.#operators ?? []), named: this.#named,
      subagents: this.listed?.entries ?? null, shells: this.#shells?.entries ?? null,
    });
  }

  /** The Activity line: a chip per kind the page reads, with its mark, name, how many of
   * its items the thread holds and its level where it isn't shown, each opening the
   * `Levels` row at its kind; then `Levels`, which opens and closes the row, and `Just
   * the chat`, or `Show everything` once every kind is hidden. The row starts open above
   * 720 px and closed at 720 px and under. */
  #activityLine(counts: Record<Kind, number>) {
    const levels = this.#levels;
    const read: Record<Kind, boolean> = {
      mail: this.#mail !== null, foryou: this.#mail !== null, round: this.#named !== null, hook: true, bg: true,
    };
    const kinds = KINDS.filter((kind) => read[kind]);
    const all = chatOnly(levels);
    if (this.#levelsOpen === null) this.#levelsOpen = !window.matchMedia("(max-width: 720px)").matches;
    const open = this.#levelsOpen;
    return html`<div class="acts" data-part="activity" role="group" aria-label="Activity">
      <div class="row1"><span class="lbl0">Activity</span>
      ${kinds.map((kind) => html`<button type="button" class="kchip" data-kind=${kind} data-level=${levels[kind]}
        aria-expanded=${open ? "true" : "false"} aria-controls="levels"
        aria-label=${`${KIND_NAMES[kind]}: ${counts[kind]} in this thread, ${levels[kind]}. Opens the levels`}
        @click=${() => void this.#openLevels(kind)}><span class="mk" data-m=${kind} aria-hidden="true"></span><span
        class="lbl">${KIND_NAMES[kind]}</span><span class="c">${counts[kind]}</span>${
        levels[kind] !== "shown" ? html`<span class="lv">${levels[kind]}</span>` : nothing}</button>`)}
      <span class="end"><button type="button" class="link" data-action="levels" aria-expanded=${open ? "true" : "false"}
        aria-controls="levels" @click=${() => {
          this.#levelsOpen = !open;
          this.requestUpdate();
        }}>${open ? HIDE_LEVELS : LEVELS}</button><button type="button" class="link" data-action="just-chat"
        @click=${() => this.#setLevels(chatPressed(levels))}>${all ? SHOW_EVERYTHING : JUST_THE_CHAT}</button></span></div>
      ${open ? html`<div class="levels" id="levels" data-part="levels" role="group" aria-label="Activity levels">
        ${kinds.map((kind) => html`<div class="lvrow" data-kind=${kind}>
          <span class="nm"><span class="mk" data-m=${kind} aria-hidden="true"></span><span class="kl">${KIND_NAMES[kind]}</span><span
            class="c">${counts[kind]}</span></span>
          <moxi-ui-switch label=${`${KIND_NAMES[kind]} level`} value=${levels[kind]}
            @moxi-switch-change=${(event: CustomEvent<SwitchChange>) => {
              const level = levelOf(event.detail.value);
              if (level !== null) this.#setLevels({ ...this.#levels, [kind]: level });
            }}>${LEVEL_CHOICES.map((choice) => html`<moxi-ui-segment value=${choice.level}>${choice.words}</moxi-ui-segment>`)}</moxi-ui-switch>
          <button type="button" class="only" data-action="show-only" aria-label=${`${SHOW_ONLY} ${KIND_NAMES[kind]}`}
            @click=${() => this.#setLevels(showOnly(this.#levels, kind))}>${SHOW_ONLY}</button>
          <button type="button" class="only" data-action="hide-only" aria-label=${`${HIDE_ONLY} ${KIND_NAMES[kind]}`}
            @click=${() => this.#setLevels(hideOnly(this.#levels, kind))}>${HIDE_ONLY}</button>
        </div>`)}
        <p class="dim note">${LEVELS_NOTE}</p>
      </div>` : nothing}
    </div>`;
  }

  /** Opens the `Levels` row and moves the focus to `kind`'s chosen level. */
  async #openLevels(kind: Kind): Promise<void> {
    this.#levelsOpen = true;
    this.requestUpdate();
    await this.updateComplete;
    this.renderRoot.querySelector<HTMLElement>(
      `[data-part="levels"] .lvrow[data-kind="${kind}"] moxi-ui-segment[tabindex="0"]`)?.focus();
  }

  /** The `Mail from` line: who mailed the name in the newest span, most first, each
   * pressable to its latest message; what the name sent; and the mail held for it while
   * the session holds it. */
  #mailFrom(held: string | null) {
    const senders = this.#senders;
    if (senders === null && held === null) return nothing;
    const list = senders?.senders ?? [];
    if (!list.length && !senders?.sent && held === null) return nothing;
    const now = Date.now();
    return html`<dt>Mail from</dt><dd class="strip" data-line="senders">${list.map((one) => html`<button type="button"
        class=${(this.#bumped.get(one.qualified) ?? 0) > now ? "bump" : ""} data-sender=${one.qualified}
        aria-label=${`${one.qualified}, ${one.count}. Go to the latest`} @click=${() => void this.#jump(one)}>${
        one.qualified} <b>${one.count}</b></button>`)}${senders !== null && senders.sent > 0
        ? html`<span class="d" data-line="sent">${list.length ? " · " : ""}sent ${senders.sent}</span>` : nothing}${
        held !== null ? html`<span class="d" data-line="held">${list.length || senders?.sent ? " · " : ""}${held}</span>`
        : nothing}</dd>`;
  }

  /** Opens a sender's latest message in the span: mail at minimal first where it is
   * hidden, and `Earlier` read until the message's time is among the records. */
  async #jump(sender: Sender): Promise<void> {
    if (this.#levels.mail === "hidden") this.#setLevels({ ...this.#levels, mail: "minimal" });
    const still = this.#still();
    for (;;) {
      const from = loadedFrom(this.loadedRows);
      if (from !== null && from <= sender.at) break;
      if (!(await this.readEarlier())) break;
      if (!still()) return;
    }
    await this.#mailRead;
    await this.updateComplete;
    if (!still()) return;
    const found = this.renderRoot.querySelectorAll<HTMLElement>(
      `ol.thread > li[data-author="${CSS.escape(sender.qualified)}"]`);
    const last = found[found.length - 1];
    if (last === undefined) return;
    last.scrollIntoView({ block: "center" });
    last.classList.add("flash");
    setTimeout(() => last.classList.remove("flash"), BUMP_MS);
  }

  /** The dock, at the desk only: the answers to the session's open questions (rounds'
   * block for each span that has one), its busy agents (turns), and comms' message box
   * while the name is bound to the session. */
  #dock(spans: readonly Span[] | null) {
    if (gateway()) return nothing;
    const asked = offers("rounds", "answers") ? (this.#named ?? []).filter(({ named }) => named.questions.length) : [];
    const open = asked.length ? openQuestions(asked).length : 0;
    // With sessions' shells read, the running ones are drawn from them, so turns' own
    // shells are left out of its busy agents.
    const busy = busyOf(this.#live).filter((agent) => this.#shells === null || agent.kind !== "shell");
    const shells = (this.#shells?.entries ?? []).filter((shell) => this.#runningShells.has(shellKey(shell)));
    const newest = spans?.[0] ?? null;
    const to = newest !== null && newest.until === null && offers("comms", "send") ? newest.qualified : null;
    if (!open && !busy.length && !shells.length && to === null) return nothing;
    if (open && this.#answersOpen === null) this.#answersOpen = !window.matchMedia("(max-width: 720px)").matches;
    const unfolded = this.#answersOpen === true;
    const iso = (at: number): string => new Date(at * 1000).toISOString(); // noqa: MX7 -- an attribute value for rounds' block
    return html`<div class="dock" data-part="dock">
      ${open ? html`<section class="ans" data-part="answers">
        <div class="ah"><span class="lead">Answer its questions</span><span class="d">${open} open</span>
          <button type="button" class="link" data-action="fold-answers" aria-expanded=${unfolded ? "true" : "false"}
            @click=${() => {
              this.#answersOpen = !unfolded;
              this.requestUpdate();
            }}>${unfolded ? "Fold" : "Unfold"}</button></div>
        <div class="ab" ?hidden=${!unfolded}>${repeat(asked, ({ span }) => `${span.qualified}|${span.from}|${span.until}` /* noqa: MX7 -- a key */,
          ({ span }) => html`<div class="placed" data-place="rounds:answers" data-attrs=${JSON.stringify(span.until !== null
            ? { name: span.qualified, since: iso(span.from), until: iso(span.until) }
            : { name: span.qualified, since: iso(span.from) })}></div>`)}</div>
      </section>` : nothing}
      ${busy.length || shells.length ? html`<div class="bgstrip" data-kind="bg" data-part="busy" role="group" aria-label="Background">
        <span class="lbl"><span class="mk" data-m="bg" aria-hidden="true"></span>Background</span>
        ${busy.map((agent) => {
          const words = html`<span class="kind">${agent.kind}</span>${agent.what !== null ? html`<span>${agent.what}</span>`
            : nothing}<span class="st">${agent.state}</span>`;
          const opens = agent.kind === "subagent" ? this.#entryOf(agent.id) : null;
          return opens !== null ? html`<button type="button" class="chip" data-agent=${agent.id} data-action="busy"
              aria-label=${`${agent.kind} ${agent.what ?? agent.id}, ${agent.state}. Opens its transcript`}
              @click=${(event: MouseEvent) => this.#openPane({ kind: "agent", target: opens }, event.currentTarget as Element)}>${
              words}</button>`
            : html`<span class="chip" data-agent=${agent.id}>${words}</span>`;
        })}
        ${shells.map((shell) => {
          const what = shellWhat(shell);
          return html`<button type="button" class="chip" data-shell=${shell.id} data-action="shell"
            aria-label=${`shell ${what ?? shell.id}, running. Opens its output`}
            @click=${(event: MouseEvent) => this.#openPane({ kind: "shell", key: shellKey(shell) }, event.currentTarget as Element)}><span
            class="kind">shell</span>${what !== null ? html`<span>${what}</span>` : nothing}<span class="st">running</span></button>`;
        })}
      </div>` : nothing}
      ${to !== null && this.target !== null ? keyed(to, html`<div class="placed" data-part="send" data-place="comms:send"
        data-attrs=${JSON.stringify({ to, session: this.target.session })}></div>`) : nothing}
    </div>`;
  }

  /** What the pane opens for the subagent sessions lists as `agentId`; null where it
   * lists none such, or can't open one. */
  #entryOf(agentId: string): Target | null {
    const listing = this.listed;
    const entry = listing?.entries.find((one) => one.agent_id === agentId);
    return listing !== null && entry !== undefined ? entryView(entry, listing.harness).target : null;
  }

  protected renderRecords(shown: Pages, rows: readonly Row[]): unknown {
    if (!this.#threading) {
      // A session drawn as its records (an OpenCode child session) still shows the hook
      // results turns kept for it, among its records, at the Hooks level.
      const kept = this.#kept;
      if (kept === null || !kept.length) return super.renderRecords(shown, rows);
      const levels = this.levels;
      return html`<ol data-part="records" aria-label="Records, oldest first">
        ${repeat(keptAmong(rows, shown.items, kept), (item) => item.key, (item) => item.type === "record"
          ? this.renderItem(item.item)
          : levels.hook !== "hidden" ? this.#threadItem(item, levels, new Set(), false) : nothing)}</ol>`;
    }
    const operators = new Set(this.#operators ?? []);
    const items = this.#items(shown, rows);
    const levels = this.levels;
    this.#counts = countsOf(items, levels);
    const drawn = items.filter((item) => {
      if (omittedAtMinimal(item, levels)) return false;
      const kind = kindOf(item);
      return kind === null || levels[kind] !== "hidden";
    });
    this.#tintFrom ??= loadedFrom(rows);
    const landing = new Set<ThreadItem["type"]>([
      ...(this.#mail !== null && !this.#drawn.mail ? ["mail", "yours"] as const : []),
      ...(this.#named !== null && !this.#drawn.rounds ? ["round", "question"] as const : []),
      ...(this.#kept !== null && !this.#drawn.kept ? ["kept"] as const : []),
    ]);
    this.#drawn = { mail: this.#drawn.mail || this.#mail !== null, rounds: this.#drawn.rounds || this.#named !== null,
                    kept: this.#drawn.kept || this.#kept !== null };
    const fresh = freshKeys(items, this.#seen, this.#tintFrom, landing);
    this.#seen = new Set([...(this.#seen ?? []), ...items.map((item) => item.key)]);
    return html`<ol class="thread" data-part="records" aria-label="The thread, oldest first">
      ${repeat(drawn, (item) => item.key, (item) => this.#threadItem(item, levels, operators, fresh.has(item.key)))}</ol>`;
  }

  #open(key: string, start: boolean): boolean {
    return this.#cards.get(key) ?? start;
  }

  #toggleCard(key: string, start: boolean): void {
    this.#cards.set(key, !this.#open(key, start));
    this.requestUpdate();
  }

  /** One item of a kind: its one line at `minimal`, else its card, bordered in its kind's
   * colour, whose head opens its body. */
  #kindItem(item: ThreadItem, kind: Kind, level: Level, fresh: boolean, sum: unknown, at: number | null,
            body: () => unknown, start = false, author: string | null = null) {
    const mark = html`<span class="mk" data-m=${kind} aria-hidden="true"></span>`;
    const time = at !== null ? html`<span class="t">${times.clock(at)}</span>` : nothing;
    if (level === "minimal") {
      return html`<li class=${fresh ? "act fresh" : "act"} data-kind=${kind} data-level="minimal" data-key=${item.key}
        data-author=${author ?? nothing}><div class="mini">${mark}<span class="kl">${KIND_WORDS[kind]}</span><span class="tx">${sum}</span>${time}</div></li>`;
    }
    const open = this.#open(item.key, start);
    return html`<li class=${fresh ? "act fresh" : "act"} data-kind=${kind} data-level="shown" data-key=${item.key}
      data-author=${author ?? nothing}><div class="card">
        <button type="button" class="card-head" aria-expanded=${open ? "true" : "false"}
          @click=${() => this.#toggleCard(item.key, start)}><span class="k"><span class="ar" aria-hidden="true">${open ? "▾" : "▸"}</span>${
          mark}${KIND_NAMES[kind]}</span><span class="sum">${sum}</span>${time}</button>
        ${open ? html`<div class="card-body">${body()}</div>` : nothing}
      </div></li>`;
  }

  #threadItem(item: ThreadItem, levels: Readonly<Record<Kind, Level>>, operators: ReadonlySet<string>, fresh: boolean) {
    switch (item.type) {
      case "record":
        return this.renderItem(item.item, item.who === "you" ? "You" : item.who === "agent" ? this.#agentName : null);
      case "tools": {
        const open = this.#open(item.key, false);
        return html`<li class="tools" data-kind="tools" data-key=${item.key}>
          <button type="button" class="link fold" aria-expanded=${open ? "true" : "false"}
            @click=${() => this.#toggleCard(item.key, false)}>${toolsWords(item.calls, item.items.length)}</button>
          <ol ?hidden=${!open}>${item.items.map((one) => this.renderItem(one))}</ol></li>`;
      }
      case "hook": {
        const row = item.row;
        return this.#kindItem(item, "hook", levels.hook, fresh, this.#hookSum(row), item.at, () => html`
          <dl><dt>Event</dt><dd>${row.event ?? "not said"}</dd>${row.label !== null && row.label !== undefined
            ? html`<dt>Label</dt><dd>${row.label}</dd>` : nothing}</dl>
          ${this.#exact(row.text ?? null, row.text_bytes ?? null, row.truncated === true)}`);
      }
      case "delivered":
        return this.#kindItem(item, "hook", levels.hook, fresh, `delivered between turns: ${firstLine(this.#text(item.item))}`,
                              item.at, () => this.#exact(this.#text(item.item), item.item.type === "message"
                                ? item.item.row.text_bytes ?? null : null, false));
      case "kept": {
        const hook = item.hook;
        return this.#kindItem(item, "hook", levels.hook, fresh, this.#hookSum(hook), item.at, () => html`
          <dl><dt>Event</dt><dd>${hook.event ?? "not said"}</dd>${hook.tool !== null
            ? html`<dt>Tool</dt><dd>${hook.tool}</dd>` : nothing}</dl>
          ${this.#exact(hook.text, hook.text_bytes, keptCut(hook) ?? false)}`);
      }
      case "start":
        return this.#kindItem(item, "hook", levels.hook, fresh, startWords(item.hooks), item.at, () => html`
          <ul class="inj">${item.hooks.map((hook) => html`<li><details><summary>${hookWords(hook)}</summary>
            ${this.#exact(hook.text, hook.text_bytes, hook.truncated)}</details></li>`)}</ul>`);
      case "mail": {
        const mail = item.mail;
        const sum = item.kind === "foryou" ? `${mail.author} wrote to you: ${firstLine(mail.text)}`
          : `${mail.author} messaged ${toWords(mail, operators)}`;
        return this.#kindItem(item, item.kind, levels[item.kind], fresh, sum, mail.at, () => html`
          <dl><dt>From</dt><dd>${mail.author}</dd><dt>To</dt><dd>${toWords(mail, operators)}</dd>${mail.posture !== null
            ? html`<dt>Posture</dt><dd>${mail.posture}</dd>` : nothing}<dt>Id</dt><dd><code>${mail.message_id}</code></dd></dl>
          <p class="text box">${mail.text ?? "(hidden)"}</p>`, false, mail.author);
      }
      case "yours":
        return html`<li class="msg" data-kind="yours" data-role="you" data-key=${item.key} data-author=${item.mail.author}>
          <div class="who"><span>You</span><span class="tag">to ${item.name}</span><span class="t">${times.clock(item.at)}</span></div>
          <p class="text" data-line="text">${item.mail.text ?? "(hidden)"}</p>
          <p class="dim" data-line="delivery">${deliveryWords(item.mail, item.name)}</p></li>`;
      case "round": {
        const event = item.event;
        return this.#kindItem(item, "round", levels.round, fresh, roundWords(event), event.at, () => html`
          <div class="placed" data-place="rounds:round" data-attrs=${JSON.stringify(
            event.stage !== null ? { round: event.round, stage: event.stage } : { round: event.round })}></div>`, item.newest);
      }
      case "question":
        // Placed with the name too, so its answers go where the dock's do: to the name.
        return html`<li class="ask" data-kind="question" data-key=${item.key}>
          <div class="placed" data-place="rounds:answers"
            data-attrs=${JSON.stringify({ question: `${item.question.holder}/${item.question.id}`, name: item.name })}></div></li>`;
      case "bg": {
        const agent = item.agent;
        return this.#kindItem(item, "bg", levels.bg, fresh, bgWords(agent, item.ended), item.at, () => html`
          ${typeof agent.description === "string" && agent.description !== "" ? html`<p>${agent.description}</p>` : nothing}
          <p><a href=${`/m/sessions/${agent.route}`} data-action="subagent" @click=${(event: MouseEvent) => {
            if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
            event.preventDefault();
            const opens = this.#entryOf(agent.agent_id);
            if (opens !== null && opens.agent !== null) this.#openPane({ kind: "agent", target: opens }, event.currentTarget as Element);
            else navigate("sessions", agent.route + location.search);
          }}>Open its transcript</a></p>`);
      }
      case "shell": {
        const shell = item.shell;
        const sum = levels.bg === "minimal" ? shellMiniWords(shell, item.ended)
          : item.ended ? shellEndWords(shell) : shellStartWords(shell);
        const command = shell.command ?? (gateway() ? "(hidden)" : null);
        return this.#kindItem(item, "bg", levels.bg, fresh, sum, item.at, () => html`
          ${command !== null ? html`<pre class="box">${command}</pre>` : nothing}
          <p><button type="button" class="link" data-action="shell" @click=${(event: MouseEvent) =>
            this.#openPane({ kind: "shell", key: shellKey(shell) }, event.currentTarget as Element)}>Show its output</button></p>`);
      }
    }
  }

  #hookSum(hook: Row | KeptHook) {
    const words = hookWords(hook);
    return hook.outcome === "refused" ? html`<strong class="word">${words}</strong>` : words;
  }

  #text(item: Item): string | null {
    return item.type === "message" ? textView(item.row, true).shown : null;
  }

  /** A hook's or a message's exact text, with its size in bytes; `cut` says it was cut where
   * the page server cut it, or in its own words where it was cut. */
  #exact(text: string | null, bytes: number | null, cut: boolean | string) {
    const size = bytes === null ? null
      : typeof cut === "string" ? `Exact text · ${cut}`
      : `Exact text · ${fmtBytes(bytes)}${cut ? " · cut where the page server cut it" : ""}`;
    return html`${size !== null ? html`<p class="dim">${size}</p>` : nothing}<pre class="box">${text ?? "(hidden)"}</pre>`;
  }

  async #copy(key: string, text: string): Promise<void> {
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      return;
    }
    this.#copied = key;
    this.requestUpdate();
    setTimeout(() => {
      if (this.#copied !== key) return;
      this.#copied = null;
      this.requestUpdate();
    }, 1500);
  }

  /** The session's subagents. Their refusal is drawn only beside turns that were read:
   * while the turns are refused, or not read yet, it is the same lookup's refusal, which
   * the status line says in its place, and no box is drawn, as no facts, kept line or
   * Background are. */
  protected renderSubagents() {
    if (this.listingRefused && this.windowFeed?.value == null) return nothing;
    return super.renderSubagents();
  }

  render() {
    const target = this.target;
    if (target === null) return nothing;
    const feed = this.windowFeed;
    const status = openedStatus(feed);
    if (this.sessionGone || feed === null || status?.state === "gone") {
      return html`<p class="st" data-line="gone" role="status">${status?.line ?? "sessions is no longer installed."}</p>`;
    }
    const plain = headView(target, this.#head, { times });
    // An older session is resumed by no harness from where it is kept: no `Resume`, no
    // command and no message box, whatever launcher says. Only a session known to be an
    // older one is drawn so: a refusal of the ask with the key is no such knowledge, since a
    // session just started, whose transcript isn't written yet, is refused that way too.
    const older = this.isOlder;
    const box = !older && this.#resumable !== null && this.#resumable.route === this.#loadedFor && this.#resumable.yes
      ? { text: RESUME, route: boxResumeRoute(target.session) } : null;
    const answer = feed.value;
    const sessionAnswer = plain.mode === "lines" ? this.#head?.value ?? null : null;
    // A session with no facts of its own (a thread another one started) says where it is
    // kept from its turns' answer.
    const kept = older ? keptOf(sessionAnswer, sessionAnswer?.home ?? null) ?? keptOf(answer, plain.home) : null;
    const shellsUnread = older && target.agent === null && SHELL_HARNESSES.includes(target.harness) && this.#shellsUnread;
    const launch = this.#launch(target);
    const fields = answer === null ? null
      : plain.mode === "plain" ? headerFields(answer, times)
      : plain.mode === "lines" && this.#details ? detailFields(answer, times, plain.home) : null;
    const back = (event: MouseEvent): void => {
      if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      navigate("sessions", plain.back.route + location.search);
    };
    const openBox = (event: MouseEvent): void => {
      if (box === null || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      navigate("ui", box.route);
    };
    const parent = answer !== null && target.agent === null && target.harness !== "claude"
      ? parentOf(answer, target) : null;
    const openParentHead = (event: MouseEvent): void => {
      if (parent === null || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      navigate("sessions", routeOf(parent) + location.search);
    };
    let name: string | null = null;
    let where: string | null = null;
    let facts = nothing as unknown;
    let tools = nothing as unknown;
    if (sessionAnswer !== null) {
      const today = sessionAnswer.today;
      const when = (at: number): string => timeWords(at, today, today, times);
      const head = headOf({ answer: sessionAnswer, spans: this.#spans, launch, usage: this.#usage },
                          rowName(sessionAnswer, today, times), times);
      name = head.name;
      where = head.where;
      const clocks = this.#clocks;
      const clock = clocks !== null ? clockOf(clocks, target) : null;
      const clockNow = clocks !== null ? serverNow(clocks, Date.now() / 1000) : Date.now() / 1000;
      const cache = cacheOf(launch, clock, clockNow, when);
      const cold = coldCost(coldOf(launch, clock, clockNow), this.#usage);
      const spans = this.#spans;
      const newest = spans?.[0] ?? null;
      const open = newest !== null && newest.until === null;
      const now = nowWords(this.#live, this.#named !== null ? openQuestions(this.#named).length : 0, when);
      const roundNow = open ? roundNowWords(this.#named?.find((one) => one.span === newest)?.named.rounds ?? []) : null;
      const held = open && this.#roster !== null ? heldWords(rosteredOf(this.#roster, newest.qualified)) : null;
      facts = html`<dl class="facts" data-part="facts">
        <dt>Session</dt><dd><span data-line="session">${head.session}</span>${head.usage !== null
          ? html`<span class="d" data-line="usage"> · ${head.usage}</span>` : nothing}</dd>
        ${now !== null ? html`<dt>Now</dt><dd data-line="now">${now}</dd>` : nothing}
        ${roundNow !== null ? html`<dt>Round</dt><dd data-line="round">${roundNow}</dd>` : nothing}
        ${cache !== null ? html`<dt>Cache</dt><dd data-line="cache">${cache.value}${cache.tail !== null
          ? html` <span class="d">· ${cache.tail}</span>` : nothing}</dd>` : nothing}
        ${newest !== null ? this.#mailFrom(held) : nothing}
      </dl>`;
      const resume = !older && launch === null && sessionAnswer.resume !== null && sessionAnswer.resume.command !== ""
        ? sessionAnswer.resume : null;
      const copy = (what: string, text: string, words: string) => html`<button type="button"
        data-action=${`copy-${what}`} @click=${() => void this.#copy(what, text)}>${this.#copied === what ? COPIED : words}</button>`;
      tools = html`<div class="tools" data-part="tools">
        <button type="button" data-action="details" aria-expanded=${this.#details ? "true" : "false"} @click=${() => {
          this.#details = !this.#details;
          this.requestUpdate();
        }}>${plain.details}</button>
        ${copy("id", target.session, COPY_ID)}
        ${resume !== null ? html`<span class="resume" data-line="resume"><span>${RESUME}</span><code>${resume.command}</code>${
          resume.folder !== null ? html`<span class="d" data-line="resume-where">run it in ${folderWords(resume.folder, sessionAnswer.home)}</span>`
          : nothing}${copy("resume", resume.command, COPY)}${cold !== null
          ? html`<span class="d" data-line="resume-cost" title=${cold.title ?? nothing}>${cold.text}</span>` : nothing}</span>` : nothing}
      </div>`;
    }
    this.#threading = sessionAnswer !== null && target.agent === null;
    this.#agentName = name;
    this.#runningShells = this.#runningNow();
    this.#counts = null;
    // The records first: drawing them counts the thread's items for the Activity line.
    const turns = answer !== null ? this.renderTurns(target, answer, fields) : nothing;
    const counts = this.#counts as Record<Kind, number> | null;
    const working = this.#threading && name !== null ? workingWords(this.#live, name) : null;
    const rows = target.agent === null ? switchRows({
      launches: this.#running, harness: target.harness, session: target.session, live: this.#liveAll,
      asks: this.askRows ?? undefined,
      roster: this.#roster, questions: this.#asked !== null ? questionCounts(this.#asked) : null,
    }, (at) => times.clock(at)) : [];
    const pane = this.#pane;
    const frame = (col: unknown) => html`<moxi-ui-frame pane-width-px=${PANE_WIDTH_PX} back=${name ?? nothing}
      label=${pane === null ? nothing : pane.kind === "questions" ? QUESTIONS_TITLE : pane.kind === "shell" ? "Shell"
        : headingOf(null, pane.target)}
      @moxi-pane-close=${() => this.#paneClosing()}>${rows.length
        ? html`<div class="frame" data-switch>${this.#switcher(rows)}<div class="col">${this.#picker(rows, name)}${col}</div></div>`
        : html`<div class="frame"><div class="col">${col}</div></div>`}${pane !== null
        ? html`<div slot="pane" class="pane" data-part="pane">${this.#paneBody(pane)}</div>` : nothing}</moxi-ui-frame>`;
    return frame(html`<div data-part="head">
        <div class="crumb" data-line="crumb"><span class="c"><a href=${`/m/sessions/${plain.back.route}${location.search}`}
          data-action="back" @click=${back}>${plain.back.text}</a>${name !== null
          ? html`<span class="sep" aria-hidden="true">›</span><span class="nm" data-line="name">${name}</span>${where !== null
            ? html`<span class="wh" data-line="where">${where}</span>` : nothing}`
          : plain.mode === "plain" ? html`<span class="sep" aria-hidden="true">›</span><span class="nm"
            data-line="heading">${headingOf(answer, target)}</span>` : nothing}${parent !== null
          ? html`<span class="sep" aria-hidden="true">›</span><span data-line="parent">Parent session: <a
            href=${`/m/sessions/${routeOf(parent)}${location.search}`} data-action="parent-head"
            @click=${openParentHead}>${parent.session}</a></span>` : nothing}</span>
          <span class="acts"><span data-part="state"></span>${box !== null
            ? html`<a href=${`/m/ui/${box.route}`} data-action="box" @click=${openBox}>${box.text}</a>` : nothing}
            <button type="button" data-action="refresh" ?disabled=${feed.reading}
              @click=${() => this.refreshByHand()}>${plain.refresh}</button>${this.#questionsButton()}</span></div>
        ${facts}${kept !== null ? html`<p class="dim kept" data-line="kept">${kept}</p>` : nothing}${shellsUnread
          ? html`<p class="dim kept" data-line="shells-unread" role="status">${SHELLS_UNREAD}</p>` : nothing}${tools}${counts !== null ? this.#activityLine(counts) : nothing}
      </div>
      <section data-part="window" data-state=${windowView(feed).state}>
        ${status !== null ? html`<p class=${status.state === "waiting" ? "st dim" : "st"} data-line=${status.state}
          role="status">${status.line}</p>` : nothing}
        ${target.agent === null && !older && installed("turns")
          ? html`<moxi-sessions-chat .session=${target.session} .harness=${target.harness}
              .deskSessions=${this.turnsSessions?.sessions}></moxi-sessions-chat>` : nothing}
        ${turns}
        ${working !== null ? html`<p class="working" data-line="working" aria-live="polite">${working}</p>` : nothing}
      </section>
      ${this.renderSubagents()}
      ${this.#threading ? this.#dock(this.#spans) : nothing}`);
  }

  /** Goes to a running session's page, with the list's query kept. */
  #go(event: MouseEvent, route: string): void {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    navigate("sessions", route + location.search);
  }

  /** The `Running` column: launcher's running launches, each opening its page, with
   * launcher's state of it; then turns' page, where the shell offers it at the desk. */
  #switcher(rows: readonly SwitchRow[]) {
    const turns = gateway() ? null : components("turns").find((one) => one.place === "page")?.title ?? null;
    return html`<nav class="switch" data-part="switcher" aria-label="Running sessions">
      <h2>${RUNNING_LABEL}</h2>
      <ul>${repeat(rows, (row) => row.key, (row) => {
        const body = html`<span class="nm">${row.name}${row.where !== null ? html` <span class="sl">${row.where}</span>` : nothing}</span>${
          this.#waiting(row.waiting)}${
          row.busy !== null || row.held !== null ? html`<span class="st" data-line="busy">${row.busy ?? ""}${
            row.busy !== null && row.held !== null ? " · " : ""}${row.held !== null ? html`<span data-line="held">${row.held}</span>`
            : nothing}</span>` : nothing}${row.questions !== null ? html`<span class="q" data-line="questions">${row.questions}</span>`
          : nothing}`;
        return html`<li data-key=${row.key} ?data-current=${row.current}>${row.route !== null
          ? html`<a class="go" href=${`/m/sessions/${row.route}${location.search}`} data-action="switch"
              aria-current=${row.current ? "page" : nothing} @click=${(event: MouseEvent) => this.#go(event, row.route as string)}>${body}</a>`
          : html`<span class="go">${body}</span>`}${row.session !== null
          ? keyed(row.session, html`<span data-part="row-state" data-session=${row.session}></span>`) : nothing}</li>`;
      })}</ul>
      ${turns !== null ? html`<p class="past"><a href="/m/turns/" data-action="turns" @click=${(event: MouseEvent) => {
        if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        navigate("turns", "");
      }}>${turns}</a></p>` : nothing}
    </nav>`;
  }

  #waiting(waiting: SwitchRow["waiting"]) {
    if (waiting === null) return nothing;
    return html`<span class="ask" data-line="ask"><span class="moxi-state"><moxi-ui-mark plain state="yours"></moxi-ui-mark>
      <span class="moxi-need">${waiting.state}</span></span>${waiting.detail !== null
        ? html`<span class="detail">${waiting.detail}</span>` : nothing}</span>`;
  }

  /** The `Session` picker, in the column's place on a narrow screen. A session no running
   * launch holds stays picked under its own name. */
  #picker(rows: readonly SwitchRow[], name: string | null) {
    const current = rows.find((row) => row.current) ?? null;
    return html`<div class="pick" data-part="picker"><details @keydown=${(event: KeyboardEvent) => {
      const details = event.currentTarget as HTMLDetailsElement;
      if (event.key !== "Escape" || !details.open) return;
      event.stopPropagation();
      details.open = false;
      details.querySelector("summary")?.focus();
    }}>
      <summary>${PICK_LABEL}${current !== null ? `: ${pickWords(current)}` : name !== null ? `: ${name}` : ""}</summary>
      <ul aria-label="Running sessions">${repeat(rows, (row) => row.key, (row) => {
        const route = row.route;
        const body = html`${pickWords(row)}${this.#waiting(row.waiting)}`;
        return html`<li>${route !== null ? html`<a class="choice" href=${`/m/sessions/${route}${location.search}`}
          aria-current=${row.current ? "page" : nothing} @click=${(event: MouseEvent) => {
            this.#go(event, route);
            if (!event.defaultPrevented) return;
            const details = (event.currentTarget as HTMLAnchorElement).closest("details");
            if (details === null) return;
            details.open = false;
            details.querySelector("summary")?.focus();
          }}>${body}</a>`
          : html`<span class="choice">${body}</span>`}</li>`;
      })}</ul>
    </details>${this.#waiting(current?.waiting ?? null)}</div>`;
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, SessionThread);
