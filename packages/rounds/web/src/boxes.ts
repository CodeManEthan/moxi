// The rounds section: a sentence, a row of boxes for each round with a build left, and two
// shared lines under them. The open part of a row is the page's, passed in as `body`.

import { css, html, nothing } from "lit";
import type { TemplateResult } from "lit";
import { ref } from "lit/directives/ref.js";
import { repeat } from "lit/directives/repeat.js";

import { doneLine, type BoxesView, type PlanRow, type SharedName } from "./boxes-model.ts";
import { ALL_PROJECTS, KEY_TITLE, UNREADABLE_LEAD, unreadableWords } from "./model.ts";
import type { SessionLink } from "./model.ts";

/** What the page does with a row, kept out of the model so this file only draws. */
export interface BoxHands {
  open: ReadonlySet<string>;
  showDone: boolean;
  project: string | null;
  projects: readonly string[];
  keyOpen: boolean;
  onToggle: (name: string) => void;
  onExpand: () => void;
  onCollapse: () => void;
  onProject: (project: string | null) => void;
  onKey: () => void;
  onOpenName: (name: string) => void;
  onShowDone: () => void;
  onCard: (name: string) => void;
  sessionOf: (name: string) => SessionLink | null;
  onSession: (route: string) => void;
  /** The round's lines, drawn under the door when the row is open. */
  body: (name: string) => TemplateResult | typeof nothing;
  /** The closed rounds, drawn under the shared lines. */
  closed: TemplateResult | typeof nothing;
}

const partId = (name: string): string => `round-part-${name.replace(/[^A-Za-z0-9]+/g, "-")}`;

/** A name broken after each hyphen, so a narrow row wraps there. */
function hyphenated(text: string): TemplateResult {
  const parts = text.split("-");
  return html`${parts.map((part, at) => at === 0 ? part : html`-<wbr>${part}`)}`;
}

function boxesOf(row: PlanRow): TemplateResult {
  return html`<span class="bxrow" aria-hidden="true"><span class="bxgrid"
    ${ref((el) => (el as HTMLElement | undefined)?.style.setProperty("--box-count", String(row.boxes.length)))}>
    ${row.boxes.map((box) => html`<span class="bx ${box.done ? "done" : ""}"
      title=${box.stage}>${box.done ? "✓" : ""}</span>`)}</span></span>`;
}

function rowButton(row: PlanRow, hands: BoxHands): TemplateResult {
  const open = hands.open.has(row.name);
  const who = row.showProject ? html`${hyphenated(row.slug)}<span class="project">${row.project}</span>`
                               : hyphenated(row.slug);
  return html`<h3 class="span"><button type="button" class="rowbtn" data-round-btn=${row.name}
      aria-expanded=${open ? "true" : "false"} aria-controls=${open ? partId(row.name) : nothing}
      aria-label=${row.label} @click=${() => hands.onToggle(row.name)}>
    <span class="rname">${who}</span>
    ${row.boxes.length ? boxesOf(row) : nothing}
    <span class="leftw">${row.boxes.length === 0 ? "" : row.left === 0 ? "all done" : `${row.left} left`}</span>
    <span class="caret" aria-hidden="true">${open ? "▾" : "▸"}</span>
  </button></h3>`;
}

function notes(row: PlanRow): TemplateResult {
  const one = row.notes;
  return html`${one.holds.map((line) => html`<div class="onhold" data-on-hold=${row.name}>${line}</div>`)}
    ${one.stalls.map((stall) => html`<div class="stall" data-stall=${stall.key}>${stall.text}</div>`)}
    ${one.off.length ? html`<p class="stilloff" data-still-off>Still off: ${one.off.join("; ")}.</p>` : nothing}
    ${one.closeWaits.length ? html`<p class="beforeclose" data-before-close>Before it closes: ${one.closeWaits.join(", ")}.</p>` : nothing}`;
}

function door(row: PlanRow, hands: BoxHands): TemplateResult | typeof nothing {
  if (!hands.open.has(row.name)) return nothing;
  const session = hands.sessionOf(row.name);
  return html`<div class="door" id=${partId(row.name)}>
    <div class="doorhead span">
      <button type="button" class="link" data-card-for=${row.name} @click=${() => hands.onCard(row.name)}>${row.slug}: all details</button>
      <span class="dim">${row.project}</span>
      ${row.description ? html`<span class="desc">${row.description}</span>` : nothing}
      ${session ? html`<a class="session" href=${`/m/sessions/${session.route}`} title=${session.title}
        @click=${(event: Event) => { event.preventDefault(); hands.onSession(session.route); }}>${session.title}</a>` : nothing}
      ${notes(row)}
    </div>
    ${hands.body(row.name)}
  </div>`;
}

function planRow(row: PlanRow, hands: BoxHands): TemplateResult {
  const open = hands.open.has(row.name);
  return html`<div class="roundrow ${open ? "open" : ""}" data-round-row=${row.name} ?data-open=${open}>
    ${rowButton(row, hands)}${door(row, hands)}</div>`;
}

function nameButton(one: SharedName, hands: BoxHands): TemplateResult {
  return html`<button type="button" class="link" data-shared=${one.name} @click=${() => hands.onOpenName(one.name)}>${one.label}</button>`;
}

function names(list: readonly SharedName[], hands: BoxHands): TemplateResult {
  return html`${list.map((one, at) => html`${at ? ", " : ""}${nameButton(one, hands)}`)}`;
}

/** The sentence, the controls and the rows, one board. */
export function roundsSection(view: BoxesView, hands: BoxHands): TemplateResult {
  const doneText = doneLine(view.doneCount, view.doneWaiting);
  return html`
    <div class="roundsbar">
      <p class="sentence">${view.sentence}</p>
      <span class="grow"></span>
      <button type="button" class="btn" @click=${() => hands.onExpand()}>Expand all</button>
      <button type="button" class="btn" @click=${() => hands.onCollapse()}>Collapse all</button>
      <select aria-label="Project" .value=${hands.project ?? ""} @change=${(event: Event) => {
        const picked = (event.target as HTMLSelectElement).value;
        hands.onProject(picked === "" ? null : picked);
      }}>
        <option value="">${ALL_PROJECTS}</option>
        ${hands.projects.map((name) => html`<option value=${name}>${name}</option>`)}
      </select>
      <button type="button" class="keybtn" aria-expanded=${hands.keyOpen ? "true" : "false"}
        @click=${() => hands.onKey()}>${KEY_TITLE}</button>
    </div>
    <div class="board"><div class="inner">
      ${repeat(view.rows, (row) => row.name, (row) => planRow(row, hands))}
      ${view.unreadable.map((one) => html`<div class="roundrow unread" data-round-row=${one.name}>
        <div class="span unrow"><span class="rname">${one.showProject ? `${one.project}/` : ""}${hyphenated(one.slug)}</span>
          <span class="w-bad">${UNREADABLE_LEAD}</span>
          <span class="dim reason">${unreadableWords(one)}</span></div></div>`)}
      ${view.designing.length ? html`<p class="shared span" data-designing>Still being designed: ${names(view.designing, hands)}</p>` : nothing}
      ${repeat(view.designingRows, (row) => row.name, (row) => planRow(row, hands))}
      ${view.doneCount ? html`<p class="shared span" data-all-done>${doneText}
        ${view.doneNames.length ? html`<button type="button" class="link" aria-expanded=${hands.showDone ? "true" : "false"}
          @click=${() => hands.onShowDone()}>${hands.showDone ? "Hide them" : "Show them"}</button>` : nothing}
        ${hands.showDone ? html`<span class="shared-names">${names(view.doneNames, hands)}</span>` : nothing}</p>` : nothing}
      ${repeat(view.doneRows, (row) => row.name, (row) => planRow(row, hands))}
      ${hands.closed}
    </div></div>`;
}

export const BOX_STYLES = css`
  .roundsbar { display: flex; flex-wrap: wrap; align-items: baseline; gap: 8px 10px; margin: 0 0 12px; }
  .roundsbar .sentence { margin: 0; flex: 1 1 16em; }
  .roundrow { display: grid; grid-template-columns: subgrid; box-sizing: border-box;
              border: 1px solid var(--moxi-border); border-radius: 8px; margin: 0 0 8px;
              --row-room: calc(var(--board-room, 100%) - 2px); }
  .roundrow.open { border-color: var(--moxi-border-strong); }
  .roundrow > .span, .door, .door > *, .shared { grid-column: 1 / -1; }
  /* A spanning block must not size the line columns: the open lines do that. */
  .roundrow > .span, .door > .span, .shared { min-width: 0; }
  /* When the line grid is wider than the board, the heading, the door and a shared line
   * stay in the shown width. A set width would size the grid, so this only caps it. */
  .roundrow > h3.span, .doorhead, .shared, .unrow { position: sticky; left: 0; min-width: 0;
    max-width: var(--board-room, 100%); box-sizing: border-box; }
  .roundrow > h3.span, .doorhead, .unrow { max-width: var(--row-room); }
  .door { display: grid; grid-template-columns: subgrid; padding: 0 0 8px; }
  .door .box { border: 0; margin: 0; }
  .door .onhold, .door .stall { margin: 0; flex-basis: 100%; }
  .rowbtn { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 10px; width: 100%;
            background: none; border: 0; padding: 8px 10px; cursor: pointer; text-align: left; color: inherit;
            font: inherit; }
  .rname { min-width: 0; overflow-wrap: anywhere; }
  .rname .project { color: var(--moxi-text-dim); margin-left: 6px; }
  .bxrow { flex: 1 1 120px; min-width: 0; }
  /* All lines share columns. The cap gives a single line the same 56 px limit per box. */
  .bxgrid { --box-gap: 3px; display: grid; grid-template-columns: repeat(auto-fit, minmax(24px, 1fr));
    gap: var(--box-gap); max-width: calc((56px + var(--box-gap)) * var(--box-count) - var(--box-gap)); }
  .bx { box-sizing: border-box; height: 14px;
        border: 1px solid var(--moxi-border-strong); border-radius: 3px; }
  .bx.done { background: var(--moxi-state-done); border-color: var(--moxi-state-done); color: var(--moxi-bg);
             display: flex; align-items: center; justify-content: center; font-size: 10px; line-height: 1; }
  .leftw, .caret { flex: none; white-space: nowrap; }
  .caret { color: var(--moxi-text-dim); }
  .doorhead { display: flex; flex-wrap: wrap; gap: 4px 10px; align-items: baseline; padding: 0 10px 8px; }
  .stilloff, .beforeclose { flex-basis: 100%; margin: 0; }
  .shared { margin: 8px 0; overflow-wrap: anywhere; }
  .shared-names { display: block; margin-top: 4px; }
  .unrow { display: flex; flex-wrap: wrap; gap: 6px; align-items: baseline; padding: 8px 10px;
           box-sizing: border-box; }
  h3 { margin: 0; font: inherit; font-weight: inherit; }
  .phone .bxrow { flex-basis: 100%; order: 4; }
  .phone .leftw { margin-left: auto; }
  /* The desk line grid cannot fit a phone without its marks sitting past the board.
   * The row keeps its door and its boxes; the steps are on the sheet. */
  .phone .board .inner { grid-template-columns: minmax(0, 1fr); }
  .phone .board .line { display: none; }
  .phone .board .foldin, .phone .board .usualin { grid-column: 1 / -1; padding-inline: 10px; }
  .phone .door .foldin moxi-ui-rail { display: none; }
`;
