// The title line in Home's launch box, the first line above the box's text: `Title`, dim,
// then a button with the name a press now gives and a caret, its name underlined dashed,
// `for this launch` dim after it while the name was typed here. The button opens a popup under
// it: a `This launch` field holding the name typed for this launch, the rendered name as its
// placeholder, then what the caller puts under it (the note and the template's editor).
//
// prompt.ts holds the state and calls these; name-model.ts has the words. Every string goes
// into the page as text, and a long name wraps anywhere, never cut.

import { css, html, nothing } from "lit";
import type { TemplateResult } from "lit";
import {
  // keep-sorted start
  FOR_THIS_LAUNCH,
  THIS_LAUNCH,
  TITLE,
  // keep-sorted end
} from "./name-model.ts";
import type { TitleFace } from "./name-model.ts";

/** What the title line draws: its face, whether its popup is open, the field's value and
 * placeholder, what stands under the field, and what a press and a typed key do. */
export interface TitleView {
  face: TitleFace;
  open: boolean;
  typed: string;
  placeholder: string;
  body: TemplateResult | typeof nothing;
  onToggle: () => void;
  onType: (value: string) => void;
}

/** The title line, with its popup while it is open. The button's name is `Title: <name>`. */
export function titleLine(view: TitleView): TemplateResult {
  const face = view.face;
  return html`<div class="title" data-title><span class="k" aria-hidden="true">${TITLE}</span><span
    class=${view.open ? "anchor open" : "anchor"}><button type="button" class="tface" aria-haspopup="dialog"
      aria-expanded=${view.open ? "true" : "false"} aria-label=${`${TITLE}: ${face.text}`} @click=${view.onToggle}><span
      class=${face.dim ? "tn p" : "tn"}>${face.text}</span><span class="v" aria-hidden="true">▾</span></button>${
      view.open ? titlePopup(view) : nothing}</span>${
      face.typed ? html`<span class="tfor" data-for>${FOR_THIS_LAUNCH}</span>` : nothing}</div>`;
}

function titlePopup(view: TitleView): TemplateResult {
  return html`<div class="menu ttl" data-menu="title" role="dialog" aria-label=${TITLE}>
    <div class="tl"><span class="k">${THIS_LAUNCH}</span><input class="tthis" type="text" aria-label=${THIS_LAUNCH}
      autocomplete="off" spellcheck="false" .value=${view.typed} placeholder=${view.placeholder}
      @input=${(event: Event) => view.onType((event.target as HTMLInputElement).value)}></div>
    ${view.body}
  </div>`;
}

/** The title line's styles, over the piece's own (`.anchor`, `.menu`, `.tl`, `.v`, `.p`). */
export const TITLE_STYLES = css`
  .title { display: flex; flex: none; flex-wrap: wrap; align-items: baseline; gap: 0 10px; margin: 0 0 8px;
           font-size: 13px; line-height: 18px; }
  .title > .k, .title > .tfor { flex: none; color: var(--moxi-text-dim); }
  .title > .anchor { min-width: 0; max-width: 100%; }
  .tface { max-width: 100%; padding: 0; border: 0; background: none; color: var(--moxi-text); font: inherit;
           text-align: left; overflow-wrap: anywhere; }
  .tface .tn { text-decoration: underline dashed; text-decoration-color: var(--moxi-border-strong);
               text-underline-offset: 3px; }
  .tface .v { font-size: 13px; }
  .open > .tface .tn { text-decoration-color: var(--moxi-text-dim); }
  .menu.ttl { width: 540px; max-width: calc(100vw - 32px); padding: 10px 14px 12px; }
  .ttl .tl { grid-template-columns: 84px minmax(0, 1fr); }
  .ttl .tthis { width: 100%; min-width: 0; padding: 4px 8px; border: 1px solid var(--moxi-border); border-radius: 6px;
                outline: 0; background: none; color: var(--moxi-text); font: 13px/18px var(--moxi-font-sans); }
  .ttl .tthis:focus { border-color: var(--moxi-border-strong); }
  .ttl .tthis::placeholder { color: var(--moxi-text-dim); opacity: 1; }
  .ttl .tnote { margin-top: 6px; padding: 0; }
  .ttl .tpl { margin: 6px 0 0; padding: 0; border: 0; }
`;
