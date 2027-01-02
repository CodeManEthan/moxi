// The open round's dependency path. Its lines follow the laid-out boxes, including
// boxes that grow when a branch wraps or the font changes. Under it, in the order they
// are drawn: the round's bar, the lines of builds still with their builder, and the door
// to each build's time.

import { css, html, nothing, svg } from "lit";
import type { TemplateResult } from "lit";
import { ref } from "lit/directives/ref.js";
import { repeat } from "lit/directives/repeat.js";
import type { Times } from "/m/ui/client.js";

import type { Board } from "./feed.ts";
import {
  headingWorker, landedWords, plannedWords, savedUsage, sessionRoute, stageLanded, usualWords, type Lengths,
} from "./model.ts";
import { buildName, buildStep, designSettled, layoutPath, pathState, START } from "./path-model.ts";
import { splitRound, type Round } from "./row-model.ts";

interface PathHands {
  times: Times;
  lengths: Lengths;
  hasSessions: boolean;
  onRecord: (column: string, stage: string | null) => void;
  onSession: (route: string) => void;
}

/** The round's time parts, which stand under its path (`roundTimes`): its bar, drawn
 * before the lines of the builds still with their builder, and the door to each build's
 * time, drawn after them. The document holds them in that order, so a keyboard and a
 * screen reader meet them as they are drawn. */
export interface PathTime {
  bar: TemplateResult | typeof nothing;
  each: TemplateResult | typeof nothing;
}

const positioned = new WeakSet<Element>();

function drawLines(canvas: HTMLElement): void {
  const origin = canvas.getBoundingClientRect();
  const rects = new Map([...canvas.querySelectorAll<HTMLElement>("[data-lane]")].map((node) => [
    node.dataset.lane!, node.getBoundingClientRect(),
  ]));
  let loop = 0;
  for (const line of canvas.querySelectorAll<SVGPathElement>("path[data-from]")) {
    const from = rects.get(line.dataset.from!)!;
    const to = rects.get(line.dataset.to!)!;
    const x = from.right - origin.left;
    const y = from.top + from.height / 2 - origin.top;
    const endX = to.left - origin.left;
    const endY = to.top + to.height / 2 - origin.top;
    if (line.hasAttribute("data-loop")) {
      const track = canvas.querySelectorAll(".path-loop")[loop++].getBoundingClientRect();
      const below = track.top + track.height / 2 - origin.top;
      line.setAttribute("d", `M${x} ${y}h12V${below}H${endX - 12}V${endY}h12`);
      continue;
    }
    const jump = line.dataset.via ? line.dataset.via.split(" ").map((key) => rects.get(key)!) : [];
    let drawing = `M${x} ${y}`;
    let previousX = x;
    let previousY = y;
    for (const rect of [...jump, to]) {
      const nextX = rect.left - origin.left;
      const nextY = rect.top + rect.height / 2 - origin.top;
      const middle = (previousX + nextX) / 2;
      drawing += `C${middle} ${previousY} ${middle} ${nextY} ${nextX} ${nextY}`;
      if (rect !== to) drawing += `h${rect.width}`;
      previousX = rect.right - origin.left;
      previousY = nextY;
    }
    line.setAttribute("d", drawing);
  }
}

function watchFrame(): (element?: Element) => void {
  let observer: ResizeObserver | undefined;
  return (element) => {
    observer?.disconnect();
    if (!(element instanceof HTMLElement)) return;
    const canvas = element.querySelector<HTMLElement>(".path-canvas")!;
    observer = new ResizeObserver(() => {
      if (!canvas.clientWidth || !canvas.querySelector("svg")?.getClientRects().length) return;
      drawLines(canvas);
      if (positioned.has(element)) return;
      const first = canvas.querySelector<HTMLElement>("[data-path-first]");
      if (first) element.scrollLeft = first.offsetLeft - 12;
      positioned.add(element);
    });
    observer.observe(canvas);
    for (const node of canvas.querySelectorAll("[data-lane]")) observer.observe(node);
  };
}

function columnHeading(index: number, count: number): string {
  if (count === 1) return index === 1 ? "1 build" : "then 1";
  return `${index === 1 ? "" : "then "}${count} side by side`;
}

export function roundPath(round: Round, board: Board, hands: PathHands, time: PathTime): TemplateResult {
  const { builds, design } = splitRound(round, board.columns);
  const { columns, lines } = layoutPath(builds);
  const boxes = new Map(builds.map((build) => [build.id, {
    build, name: buildName(build), ...pathState(build, round, board, builds),
  }]));
  const designDone = designSettled(round, board);
  const hasDesign = design.has("design");
  const start = hasDesign ? "Design" : "Start";
  const first = columns.findIndex((column, at) => at === 0 ? !designDone
    : column.some((lane) => lane.kind === "build" && boxes.get(lane.key)?.state !== "done"));
  const opened = round.opened_at ? hands.times.date(round.opened_at, { words: true, now: board.today }) : "";
  const title = `path-${round.name}`;

  const box = (key: string): TemplateResult => {
    if (key === START) return html`<li class="path-node start" data-lane=${START}>
      ${hasDesign ? html`<button type="button" class="link" data-path-design
        @click=${() => hands.onRecord("design", null)}>${start}</button>` : start}</li>`;

    const one = boxes.get(key)!;
    const predecessors = lines.filter((line) => line.to === key).map((line) => boxes.get(line.from)?.name ?? start);
    const after = `after ${predecessors.join(" and ")}`;
    const route = hands.hasSessions ? sessionRoute(headingWorker(one.build.line.workers)) : null;
    const about = [one.state, ...(one.stuck ? ["stuck"] : []), ...one.marks, ...one.details].join(", ");
    const description = `${title}-${key}`;
    return html`<li class="path-node" data-lane=${key} data-path-stage=${key} data-state=${one.state}
        ?data-stuck=${one.stuck} title=${about}>
      <div class="path-name">${route ? html`<a href=${`/m/sessions/${route}`} aria-describedby=${description}
        @click=${(event: MouseEvent) => {
          if (event.metaKey || event.ctrlKey || event.altKey || event.shiftKey) return;
          event.preventDefault();
          hands.onSession(route);
        }}>${one.name}</a>` : one.name}</div>
      <button type="button" class="path-record" aria-label=${`${one.name}: build record`}
        aria-describedby=${description} @click=${() => hands.onRecord(buildStep(one.build), key)}>
        <span aria-hidden="true">›</span></button>
      <div class="path-state" aria-hidden="true">
        ${one.state === "done" ? html`<span class="path-check">✓</span>` : nothing}
        ${one.state}${one.marks.length ? html`<span class="path-mark" data-mark=${one.marks[0]}>${one.marks[0]}</span>` : nothing}
      </div>
      <span class="path-after" aria-hidden="true">${after}</span>
      <span class="path-read" id=${description}>${about}, ${after}</span>
    </li>`;
  };
  const loops = lines.filter((line) => line.loops);
  // The builds still with their builder, and a build handed over where a range was saved for it.
  const usual = builds.map((build) => ({ build, saved: savedUsage(board, round.name, build.line.stage) }))
    .filter(({ build: { line }, saved }) => line.building && (line.building.handed_over_at === null || saved))
    .map(({ build, saved }) => usualWords({ ...build.line, stage: buildName(build) }, board.usual, board.columns,
                                          hands.lengths, saved)).filter((one) => one !== null);
  // A build whose newest build landed: how it held against the range saved for it.
  const landed = builds.filter((build) => !build.line.building).map((build) => {
    const words = stageLanded(board, round.name, build.line.stage);
    return words ? landedWords(buildName(build), words) : null;
  }).filter((one) => one !== null);
  const planned = builds.map((build) => plannedWords({ ...build.line, stage: buildName(build) }, board.usual,
    board.usual_usage, board.columns, hands.lengths)).filter((one) => one !== null);

  return html`<div class="path-frame" role="region" aria-label=${`Build path for ${round.slug}`}
      tabindex="0" ${ref(watchFrame())}>
    <div class="path-canvas">
      <svg class="path-lines" aria-hidden="true">
        ${lines.map((line) => svg`<path data-from=${line.from} data-to=${line.to}
          data-via=${line.via.join(" ")} ?data-loop=${line.loops}></path>`)}
      </svg>
      <div class="path-columns">${repeat(columns, (_, index) => index, (column, index) => {
        const heading = index === 0 ? opened ? `started ${opened}` : start
          : columnHeading(index, column.filter((lane) => lane.kind === "build").length);
        return html`<section class="path-column" ?data-path-first=${index === first}>
          <h4>${heading}</h4>
          <ul role="list" aria-label=${heading}>${repeat(column, (lane) => lane.key, (lane) => lane.kind === "build"
            ? box(lane.key)
            : html`<li class="path-pass" data-lane=${lane.key} aria-hidden="true"></li>`)}</ul>
        </section>`;
      })}</div>
      ${loops.map(() => html`<div class="path-loop" aria-hidden="true"></div>`)}
    </div>
  </div>
  ${time.bar}
  ${usual.length || landed.length || planned.length ? html`<div class="path-usual">${[...usual, ...landed, ...planned].map((one) => html`<p class="usual"
    title=${one.title || nothing}>${one.text}</p>`)}</div>` : nothing}
  ${time.each}`;
}

export const PATH_STYLES = css`
  .path-frame { min-width: 0; max-width: 100%; overflow-x: auto; overscroll-behavior-inline: contain;
                border-block-start: 1px solid var(--moxi-border); }
  .path-canvas { position: relative; width: max-content; padding: 10px 12px; }
  .path-columns { display: grid; grid-auto-flow: column; grid-auto-columns: 196px; column-gap: 40px; }
  .path-column h4 { font: inherit; font-weight: 600; color: var(--moxi-text-dim); margin: 0 0 7px; }
  .path-column ul { display: grid; gap: 8px; list-style: none; margin: 0; padding: 0; }
  .path-node, .path-pass { box-sizing: border-box; min-height: 60px; }
  .path-node { position: relative; display: grid; grid-template-columns: minmax(0, 1fr) auto;
               align-items: center; align-content: center; gap: 3px 4px; padding: 6px 8px;
               background: var(--moxi-bg-raised); border: 1px solid var(--moxi-border-strong); border-radius: 6px;
               overflow-wrap: anywhere; }
  .path-node.start { font-weight: 600; }
  .path-node[data-state="done"] { color: var(--moxi-text-dim); background: var(--moxi-bg); }
  .path-node[data-state="under way"] { color: var(--moxi-text); background: var(--moxi-accent-soft);
                                      border-color: var(--moxi-accent); }
  .path-node:is([data-state="started"], [data-state="next"]) { box-shadow: inset 0 0 0 1px var(--moxi-border-strong); }
  .path-node[data-stuck] { border-color: var(--moxi-state-failed); box-shadow: inset 0 0 0 1px var(--moxi-state-failed); }
  .path-name { font-weight: 600; }
  .path-name a { color: var(--moxi-accent); }
  .path-record { border: 0; background: transparent; border-radius: 4px; min-width: 24px; min-height: 24px;
                 cursor: pointer; font-size: 17px; line-height: 1; }
  .path-record:hover { background: var(--moxi-bg-hover); }
  .path-state, .path-after { grid-column: 1 / -1; color: var(--moxi-text-dim); }
  .path-state { min-height: 20px; }
  .path-check { color: var(--moxi-state-done); font-weight: 700; }
  .path-mark { display: inline-block; margin-inline-start: 6px; padding-inline: 5px;
               border: 1px solid var(--moxi-border); border-radius: 4px; }
  .path-mark[data-mark="needs you"] { color: var(--moxi-text); background: var(--moxi-state-yours-soft);
                                      border-color: var(--moxi-state-yours); }
  .path-after { display: none; }
  .path-read { position: absolute; width: 1px; height: 1px; clip-path: inset(50%); overflow: hidden; }
  .path-lines { position: absolute; inset: 0; width: 100%; height: 100%; pointer-events: none;
                fill: none; stroke: var(--moxi-border-strong); stroke-width: 1.5px; }
  .path-loop { height: 8px; }
  .path-usual { padding: 2px 12px 0; }
  .path-usual p { margin: 4px 0; overflow-wrap: anywhere; }
  .phone .path-frame { overflow: visible; }
  .phone .path-canvas { width: auto; }
  .phone .path-columns { display: block; }
  .phone .path-column + .path-column { padding-top: 20px; position: relative; }
  .phone .path-column + .path-column::before { content: ""; position: absolute; top: 1px; left: 12px;
                                               height: 14px; border-inline-start: 1px solid var(--moxi-border-strong); }
  .phone .path-after { display: block; }
  .phone :is(.path-lines, .path-pass, .path-loop) { display: none; }
`;
