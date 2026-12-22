// The preview of a launch, drawn in one place for the launcher's panel and Home's box: what
// `/api/preview` answered (each refusal, the harness and where it runs, the command, the
// environment stamps and the variables taken out of it, the first turn, the rows not applied and the rows left out, the
// children the launch records, each with where it comes from, how it runs and the rows it
// sets, the warnings, and for a launch in a terminal the command to copy), then either a
// line that the request has changed since, or `Launch` while the answer holds a ticket. A
// host may draw an act beside each child and a line under them.
//
// A host draws it inside its own shadow root and adds `PREVIEW_STYLES` to its styles; every
// rule there is under `.preview` or `.copy`, so it styles nothing else the host draws.

import { css, html, nothing } from "lit";
import type { TemplateResult } from "lit";

import { commandLine, refusalLine } from "./panel.ts";
import type { Preview, PreviewChild } from "./panel.ts";
import { CHILDREN, childWords, previewIdentity } from "./preview-model.ts";
import { ACP, SESSIONS_PAGE } from "./prompt-model.ts";
import type { Times } from "/m/ui/client.js";

import { when } from "./views.ts";

export const PREVIEW_STYLES = css`
  .preview { display: grid; gap: var(--moxi-gap); min-width: 0; padding-top: var(--moxi-gap); border-top: 1px solid var(--moxi-border); }
  .preview h3 { margin: 0; font-size: 1em; }
  .preview p { margin: 0; overflow-wrap: anywhere; }
  .preview ul { display: grid; gap: 4px; margin: 0; padding: 0; list-style: none; min-width: 0; }
  .preview code, .copy code { font-family: var(--moxi-font-mono); font-size: var(--moxi-font-size-sm); overflow-wrap: anywhere; }
  .preview .block, .copy .block { display: block; padding: 6px 8px; border-radius: var(--moxi-radius); background: var(--moxi-bg-sunken);
                                  white-space: pre-wrap; word-break: break-all; }
  .preview .dim { color: var(--moxi-text-dim); font-size: var(--moxi-font-size-sm); }
  .preview .warn, .copy .warn { color: var(--moxi-warn); }
  .preview .problem { color: var(--moxi-error); }
  .copy .ok { color: var(--moxi-accent); }
  .preview .refused li { padding: 4px 8px; border-left: 3px solid var(--moxi-error); background: var(--moxi-error-soft);
                         color: var(--moxi-error); overflow-wrap: anywhere; }
  .copy { display: grid; gap: 4px; min-width: 0; }
  .copy .row { display: flex; flex-wrap: wrap; align-items: center; gap: var(--moxi-gap); }
  .preview .stamps li, .preview .warnings li { overflow-wrap: anywhere; }
  .preview .children li { display: grid; gap: 2px; padding: 4px 8px; border-left: 3px solid var(--moxi-border-strong); }
  .preview .children .head { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 10px; }
  .preview details > summary { cursor: pointer; color: var(--moxi-text-dim); }
  .preview button, .copy button { padding: 2px 10px; border: 1px solid var(--moxi-border-strong); border-radius: var(--moxi-radius);
                                  background: var(--moxi-bg-raised); color: var(--moxi-text); font: inherit; cursor: pointer; }
  .preview button:hover:not(:disabled), .copy button:hover:not(:disabled) { background: var(--moxi-bg-hover); }
  .preview button:disabled { cursor: not-allowed; opacity: 0.6; }
  .preview button.launch { justify-self: start; padding: 4px 16px; background: var(--moxi-accent); border-color: var(--moxi-accent);
                           color: var(--moxi-bg); }
`;

/** A command to copy, with `Copy` under it and what the copy did: `copied` is `key` once
 * the browser took it, `!<key>` when it did not. */
export function copyView(command: string, key: string, copied: string, onCopy: () => void): TemplateResult {
  const said = copied === key ? html`<span class="ok">Copied.</span>`
    : copied === `!${key}` ? html`<span class="warn">Select the command and copy it.</span>` : nothing;
  return html`<div class="copy"><code class="block" data-copy=${key}>${command}</code>
    <div class="row"><button data-action="copy" @click=${onCopy}>Copy</button>${said}</div></div>`;
}

/** How a host draws one preview. `stale` is the line drawn in place of `Launch` once the
 * request has changed since the preview, null while it has not. */
export interface PreviewDraw {
  stale: string | null;
  launching: boolean;
  onLaunch: () => void;
  /** The terminal command to copy, drawn by the host's own copy block. */
  copy: (command: string) => unknown;
  /** What the host draws beside each child the preview lists; nothing when absent. */
  childAct?: (child: PreviewChild) => unknown;
  /** What the host draws under the children; with it the section is drawn though the
   * preview lists none. */
  childFoot?: unknown;
}

/** The children the launch records, each with where it comes from, how it runs and the rows
 * it sets. */
function childrenView(children: readonly PreviewChild[], draw: PreviewDraw): unknown {
  if (children.length === 0 && (draw.childFoot === undefined || draw.childFoot === nothing)) return nothing;
  return html`<div class="children" data-part="children"><p class="dim">${CHILDREN}:</p>
    <ul>${children.map((child) => {
      const words = childWords(child);
      return html`<li data-child=${words.name}><span class="head"><b>${words.name}</b><span class="dim">${words.from}</span>${
        draw.childAct?.(child) ?? nothing}</span><span class="dim" data-line="runs">${words.runs}</span>${
        words.rows.length > 0 ? html`<code>${words.rows.join(" · ")}</code>` : nothing}</li>`;
    })}</ul>${draw.childFoot ?? nothing}</div>`;
}

/** Where a preview says the launch runs: in a slot, in the background, on the Sessions page
 * for an `acp` launch, else in a terminal. */
export function whereWords(target: string | null): string {
  if (target === null) return "";
  if (target === ACP) return `, on the ${SESSIONS_PAGE}`;
  return `, in ${target === "slot" ? "a slot" : target === "headless" ? "the background (headless)" : "a terminal"}`;
}

/** A preview's whole answer. */
export function previewView(preview: Preview, draw: PreviewDraw, times: Times): TemplateResult {
  const resolvedName = previewIdentity(preview);
  const launchable = preview.expires_at ? when(preview.expires_at, times) : null; // noqa: MX7 -- when calls times.moment
  return html`<div class="preview" data-part="preview" data-target=${preview.target ?? nothing}>
    <h3>Preview</h3>
    ${preview.refused.length ? html`<p class="problem">This launch is refused:</p>
      <ul class="refused">${preview.refused.map((found) => html`<li data-code=${found.code}>${refusalLine(found)}</li>`)}</ul>` : nothing}
    ${preview.harness ? html`<p>${preview.harness}${preview.mode ? ` (${preview.mode})` : ""}${whereWords(preview.target)}</p>` : nothing}
    ${resolvedName !== null ? html`<p data-field="identity"><span class="dim">Comms identity:</span> <code>${resolvedName}</code></p>` : nothing}
    ${preview.argv.length ? html`<p class="dim">It runs:</p><code class="block" data-field="argv">${commandLine(preview.argv)}</code>` : nothing}
    ${preview.stamps.length ? html`<p class="dim">With these in its environment:</p>
      <ul class="stamps">${preview.stamps.map((stamp) => html`<li><code>${stamp.name}=${stamp.value}</code></li>`)}</ul>` : nothing}
    ${preview.removes.length ? html`<p class="dim" data-line="removes">Taken out of its environment: ${preview.removes.join(", ")}</p>` : nothing}
    ${preview.first_turn ? html`<details><summary>Its first turn</summary><code class="block">${preview.first_turn}</code></details>` : nothing}
    ${preview.not_applied.length ? html`<p class="dim">Not applied: ${preview.not_applied.join(", ")}</p>` : nothing}
    ${preview.left_out.length ? html`<p class="dim" data-line="left-out">Left out: ${preview.left_out.join(", ")}</p>` : nothing}
    ${childrenView(preview.children ?? [], draw)}
    ${preview.warnings.length ? html`<ul class="warnings">${preview.warnings.map((line) => html`<li class="warn">${line}</li>`)}</ul>` : nothing}
    ${preview.command ? html`<div class="copy" data-field="command">
      <p>A launch in a terminal runs in a terminal of your own, not from this page. Copy the command and run it there:</p>
      ${draw.copy(preview.command)}
    </div>` : nothing}
    ${draw.stale !== null ? html`<p class="warn" data-line="stale">${draw.stale}</p>`
      : preview.ticket ? html`<button class="launch" data-action="launch" ?disabled=${draw.launching} @click=${draw.onLaunch}>Launch</button>
        ${launchable ? html`<p class="dim">This preview can be launched until ${launchable}.</p>` : nothing}` : nothing}
  </div>`;
}
