// The card on top of Home's Options panel: what the agent the box has on brings, drawn from
// what agent-card-model.ts works out. It is a region named after the agent: its name and
// whether it runs, with Open where a session holding it is known; Edit and Use no preset while
// a preset applies it; a preset's problems in the presets file's words; a row each for the
// model, the permissions, the tools and the skills, a press on one opening its group in
// Options; a project preset's names in order; what the preset sets off the user's usual; and
// the helpers a launch with it starts, each with Edit, and Copy on a shipped one.
//
// A host draws it inside its own shadow root and adds `CARD_STYLES` to its styles; every rule
// there is under `.acard`, so it styles nothing else the host draws. Nothing is clipped: long
// names wrap.

import { css, html, nothing } from "lit";
import type { TemplateResult } from "lit";

import { cardLabel, COPY, EDIT, HELPERS, USE_NO_PRESET } from "./agent-card-model.ts";
import type { AgentCard, CardHelper, CardRow } from "./agent-card-model.ts";
import { refusalNote } from "./fill-model.ts";
import { nameWords, NAMES, OPEN } from "./preset-model.ts";
import type { Place, RunningEntry } from "./running-model.ts";

export const CARD_STYLES = css`
  .acard { display: grid; gap: 8px; min-width: 0; margin: 0 0 14px; padding: 12px 14px; border: 1px solid var(--moxi-border);
          border-radius: 6px; overflow-wrap: anywhere; }
  .acard .ch { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 12px; min-width: 0; }
  .acard .ch h3 { min-width: 0; margin: 0; font-size: 15px; overflow-wrap: anywhere; }
  .acard .ch .st { min-width: 0; color: var(--moxi-text-dim); }
  .acard .ch .grow { flex: 1 0 0; }
  .acard .acts { display: flex; flex-wrap: wrap; gap: 4px 14px; }
  .acard button, .acard a { padding: 0; border: 0; background: none; color: var(--moxi-accent); font: inherit;
                          text-align: left; cursor: pointer; }
  .acard .fix { margin: 0; color: var(--moxi-danger); }
  .acard .rows { display: grid; gap: 2px; margin: 0; }
  .acard .cr { display: grid; grid-template-columns: 96px minmax(0, 1fr); gap: 0 10px; width: 100%; padding: 3px 0;
              color: var(--moxi-text); }
  .acard .cr .k { color: var(--moxi-text-dim); }
  .acard .cr .cv { min-width: 0; overflow-wrap: anywhere; }
  .acard .cr.dg .cv { color: var(--moxi-danger); font-weight: 600; }
  .acard .line { margin: 0; min-width: 0; color: var(--moxi-text-dim); overflow-wrap: anywhere; }
  .acard .line b.dg { color: var(--moxi-danger); }
  .acard .helpers { display: grid; gap: 2px; }
  .acard .hl { display: flex; flex-wrap: wrap; align-items: baseline; gap: 2px 14px; min-width: 0; }
  .acard .hl .nm { min-width: 0; overflow-wrap: anywhere; }
`;

/** What a host does for the card's acts. */
export interface CardActs {
  edit: () => void;
  noPreset: () => void;
  openRow: (row: CardRow) => void;
  helper: (helper: CardHelper, mode: "copy" | "edit") => void;
  /** Where `Open` goes for the launch that holds the name. */
  openHref: (holder: RunningEntry) => string;
  openHolder: (event: MouseEvent, holder: RunningEntry) => void;
  placeHref: (place: Place) => string;
  openPlace: (event: MouseEvent, place: Place) => void;
}

function stateView(card: AgentCard, acts: CardActs): TemplateResult {
  const { state, tail, holder, outsidePlace } = card.state;
  const open = holder !== null
    ? html` · <a href=${acts.openHref(holder)} data-act="open" @click=${(event: MouseEvent) => acts.openHolder(event, holder)}>${
      OPEN}</a>`
    : outsidePlace !== null
      ? html` · <a href=${acts.placeHref(outsidePlace)} data-act="open"
          @click=${(event: MouseEvent) => acts.openPlace(event, outsidePlace)}>${OPEN}</a>` : nothing;
  return html`<span class="st" data-card="state">${state}${tail === "" ? nothing : ` · ${tail}`}${open}</span>`;
}

function rowView(row: CardRow, acts: CardActs): TemplateResult {
  return html`<button type="button" class=${row.danger ? "cr dg" : "cr"} data-card-row=${row.key}
    aria-label=${`${row.label}: ${row.text}`} @click=${() => acts.openRow(row)}><span class="k">${row.label}</span><span
    class="cv">${row.text}</span></button>`;
}

function namesView(card: AgentCard): TemplateResult | typeof nothing {
  if (card.names === null) return nothing;
  return html`<p class="line" data-card="names"><span class="k">${NAMES}</span> ${card.names.map((entry, n) => {
    const words = nameWords(entry);
    return html`${n === 0 ? "" : " · "}<span data-name=${entry.name} data-state=${entry.state}>${
      words.before === "" ? "" : `${words.before} `}${entry.state === "next" ? html`<b>${entry.name}</b>` : entry.name}${
      words.after === "" ? "" : ` ${words.after}`}</span>`;
  })}</p>`;
}

function helpersView(card: AgentCard, acts: CardActs): TemplateResult | typeof nothing {
  if (card.helpers.length === 0) return nothing;
  return html`<div class="helpers" data-card="helpers"><span class="line">${HELPERS}</span>${card.helpers.map((helper) =>
    html`<div class="hl" data-helper=${helper.name}><span class="nm">${helper.name}</span>${helper.acts.map((mode) => {
      const word = mode === "copy" ? COPY : EDIT;
      return html`<button type="button" data-act=${mode} aria-label=${`${word} ${helper.name}`}
        @click=${() => acts.helper(helper, mode)}>${word}</button>`;
    })}</div>`)}</div>`;
}

/** The card for `card`, with the host's acts. */
export function cardView(card: AgentCard, acts: CardActs): TemplateResult {
  const label = cardLabel(card.name);
  return html`<section class="acard" role="region" aria-label=${label} data-card=${card.name}>
    <div class="ch"><h3>${card.name}</h3>${stateView(card, acts)}<span class="grow"></span>${card.preset === null ? nothing
      : html`<span class="acts"><button type="button" data-act="edit" aria-label=${`${EDIT} ${card.preset.name}`}
          @click=${acts.edit}>${EDIT}</button><button type="button" data-act="no-preset"
          @click=${acts.noPreset}>${USE_NO_PRESET}</button></span>`}</div>
    ${card.errors.map((problem) => html`<p class="fix" data-card="fix" data-code=${problem.code}>${refusalNote(problem)}</p>`)}
    ${card.rows.length === 0 ? nothing : html`<div class="rows">${card.rows.map((row) => rowView(row, acts))}</div>`}
    ${namesView(card)}
    ${card.off === null ? nothing : html`<p class="line" data-card="off">${card.off.lead} ${card.off.labels.map((word, at) =>
      html`${at === 0 ? "" : ", "}<b class=${word.danger ? "dg" : ""}>${word.text}</b>`)} ${card.off.tail}</p>`}
    ${helpersView(card, acts)}
  </section>`;
}
