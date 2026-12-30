// The drawing of the tray's rows, one for the Rounds page's `Your answers` and every
// `answers` block: a draft's row (its item, its answer, who records it, why it can't be
// sent, its receipt and its acts), a sent answer's row, and a receipt's lines with what
// they offer. The host keeps the state and the sending; the rows only draw it.

import { css, html, nothing } from "lit";
import type { TemplateResult } from "lit";
import type { Times } from "/m/ui/client.js";

import { chipOf, goesOnSend, kindWords, overCap, receiptLines, sendNowWords } from "./tray.ts";
import type { Draft, Reach, ReceiptLine, Tray } from "./tray.ts";

/** What a row needs of its host. */
export interface TrayHost {
  tray: Tray;
  reach: Reach;
  /** The board's day, for the receipts' times. */
  today: string;
  /** The shared time forms, following the shell's settings. */
  times: Times;
  /** Whether a send is under way, so no other starts. */
  sending: boolean;
  /** The act whose words are open to edit; null for none. */
  editing: string | null;
  /** Opens a draft's words to edit, or closes them with null. */
  edit(act: string | null): void;
  /** Posts these drafts and takes their receipts. */
  send(drafts: readonly Draft[]): void;
  /** The correction a recorded answer's ruling offers; nothing where the host offers none. */
  correction(draft: Draft): TemplateResult | typeof nothing;
  /** Draws the host again. */
  redraw(): void;
}

/** The rows' look, for a host that has none of its own. */
export const TRAY_STYLES = css`
  .trow { border-top: 1px solid var(--moxi-border); padding-top: 8px; display: flex; flex-direction: column; gap: 3px; }
  .trow .top { display: flex; gap: 8px; align-items: baseline; flex-wrap: wrap; }
  .chipline { color: var(--moxi-text-dim); overflow-wrap: anywhere; }
  .keeps { white-space: pre-line; }
  .receipt { flex-basis: 100%; display: flex; flex-direction: column; gap: 2px; overflow-wrap: anywhere; }
  .acts { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; flex-basis: 100%; }
  .well { font-family: var(--moxi-font-mono); font-size: 12px; background: var(--moxi-bg-sunken);
          border-radius: 6px; padding: 7px 10px; margin-top: 4px; overflow-wrap: anywhere; }
  .btn { border: 1px solid var(--moxi-border-strong); background: var(--moxi-bg-raised); border-radius: 6px;
         padding: 5px 10px; cursor: pointer; font: inherit; color: inherit; }
  .btn.accent { background: var(--moxi-accent); border-color: var(--moxi-accent); color: var(--moxi-bg); }
  .btn:disabled { opacity: 0.5; cursor: default; }
  .linkish { background: none; border: 0; padding: 0; cursor: pointer; text-decoration: underline;
             color: var(--moxi-text-dim); font: inherit; }
  textarea { font: inherit; color: inherit; background: var(--moxi-bg); border: 1px solid var(--moxi-border);
             border-radius: 6px; padding: 6px 8px; width: 100%; box-sizing: border-box; min-height: 54px; resize: vertical; }
  .strong { font-weight: 600; }
  .dim, .t-dim { color: var(--moxi-text-dim); }
  .t-done { color: var(--moxi-state-done); }
  .t-failed { color: var(--moxi-state-failed); font-weight: 600; }
`;

/** A draft's row: its item and answer, the words open to edit, who records it, why it
 * can't be sent, its receipt, then Edit, Send now (or Send again) and Remove. */
export function trayRow(draft: Draft, host: TrayHost): TemplateResult {
  const { tray, reach } = host;
  const notTold = draft.receipt?.state === "recorded-not-told";
  const editing = host.editing === draft.act;
  const over = overCap(draft);
  const sendsAlone = over === null && goesOnSend(draft, reach);
  return html`<div class="trow" data-act=${draft.act}>
    <div class="top"><span class="strong">${draft.holder} ${draft.item}</span><span>${kindWords(draft)}</span>
      ${draft.text && !editing ? html`<span>"${draft.text}"</span>` : nothing}</div>
    ${editing ? html`<textarea aria-label="Edit your words" .value=${draft.text ?? ""} @change=${(event: Event) => {
        tray.edit(draft.act, (event.target as HTMLTextAreaElement).value);
        host.edit(null);
      }}></textarea>` : nothing}
    <div class="chipline">${chipOf(draft, reach)}</div>
    ${over ? html`<div class="t-failed">${over}</div>` : nothing}
    ${draft.receipt ? receiptView(draft, host) : nothing}
    <div class="acts">
      ${draft.text !== null && !notTold ? html`<button type="button" class="linkish"
        @click=${() => host.edit(editing ? null : draft.act)}>Edit</button>` : nothing}
      ${notTold ? html`<button type="button" class="btn moxi-button" ?disabled=${host.sending} @click=${() => host.send([draft])}>
        Send again</button>` : sendsAlone ? html`<button type="button" class="linkish" ?disabled=${host.sending}
        @click=${() => host.send([draft])}>${sendNowWords(draft, reach)}</button>`
        : nothing}
      ${notTold ? nothing : html`<button type="button" class="linkish" @click=${() => { tray.remove(draft.act); host.redraw(); }}>
        Remove</button>`}
    </div></div>`;
}

/** A sent answer's row: its item, its answer, its state and its receipt. */
export function sentRow(draft: Draft, host: TrayHost): TemplateResult {
  return html`<div class="trow" data-act=${draft.act}>
    <div class="top"><span class="strong">${draft.holder} ${draft.item}</span><span>${kindWords(draft)}</span>
      <span class="dim">${draft.receipt?.state ?? ""}</span></div>
    ${receiptView(draft, host)}</div>`;
}

/** A receipt's lines, with what they offer: Send again, and the host's correction. */
export function receiptView(draft: Draft, host: TrayHost): TemplateResult {
  const lines = receiptLines(draft, { today: host.today, clock: host.times });
  const line = (one: ReceiptLine) => html`<div class="${one.mono ? "mono well" : ""} ${one.tone ? `t-${one.tone}` : ""} ${one.keepsBreaks ? "keeps" : ""}"
    >${one.text}</div>${one.offer === "send-again" ? html`<div class="acts"><button type="button" class="btn moxi-button"
      ?disabled=${host.sending} @click=${() => host.send([draft])}>Send again</button></div>` : nothing}
    ${one.offer === "correct" ? host.correction(draft) : nothing}`;
  return html`<div class="receipt">${lines.map(line)}</div>`;
}
