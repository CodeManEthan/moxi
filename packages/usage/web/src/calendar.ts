// The calendar of the last windows as Overview and Windows both draw it, over
// calendar-model.ts's model: a column a window, the oldest left, a cell a day, the month
// over the column where it changes and `now` under the open window, today's cell
// outlined; or the table in its place. Windows passes `pick`: then the picked column is
// boxed and each cell is a button that picks its window.
//
//   svg[data-part=calendar]          the cells (rect[data-day]), each with its words as
//                                    its title; on Windows each column a g[data-opened]
//   table[data-part=calendar-table]  a row a day: the day, its window, its cost

import { css, html, nothing, svg } from "lit";

import type { Calendar } from "./calendar-model.ts";

const CELL = 13;
const PITCH = 16;
const LEFT = 30;
const TOP = 16;

function pickKey(event: KeyboardEvent, pick: () => void): void {
  if (event.key !== "Enter" && event.key !== " ") return;
  event.preventDefault();
  pick();
}

/** The calendar drawn; with `pick`, a cell picks its column's window. */
export function calendarChart(cal: Calendar, pick: ((opened: string) => void) | null = null) {
  const width = LEFT + cal.columns.length * PITCH;
  const bottom = TOP + cal.rows.length * PITCH;
  const height = bottom + 12;
  return html`<div class="scroll"><svg class="cal" data-part="calendar" role=${pick === null ? "img" : "group"}
    aria-label=${cal.aria} width=${width} height=${height} viewBox="0 0 ${width} ${height}">${svg`
    ${cal.rows.map((row, i) => svg`<text x="0" y=${TOP + i * PITCH + CELL / 2} dominant-baseline="middle">${row}</text>`)}
    ${cal.columns.map((column, k) => svg`<g class=${column.picked ? "col picked" : "col"} data-opened=${column.opened}>
      ${column.head === null ? nothing : svg`<text class="head" x=${LEFT + k * PITCH} y="10">${column.head}</text>`}
      ${column.open ? svg`<text class="now" x=${LEFT + k * PITCH} y=${bottom + 8}>now</text>` : nothing}
      ${column.picked ? svg`<rect class="pk" x=${LEFT + k * PITCH - 1.5} y=${TOP - 1.5} width=${CELL + 3}
          height=${cal.rows.length * PITCH - PITCH + CELL + 3} rx="3"></rect>` : nothing}
      ${column.cells.map((cell, i) => {
        if (cell === null) return nothing;
        const shade = `hc h${cell.step}${cell.today ? " today" : ""}`;
        const x = LEFT + k * PITCH;
        const y = TOP + i * PITCH;
        if (pick === null) {
          return svg`<rect class=${shade} data-day=${cell.day} x=${x} y=${y} width=${CELL} height=${CELL}
            rx="2"><title>${cell.words}</title></rect>`;
        }
        const picks = () => pick(column.opened);
        return svg`<rect class=${shade} data-day=${cell.day} x=${x} y=${y} width=${CELL} height=${CELL} rx="2"
          tabindex="0" role="button" aria-label=${cell.words} @click=${picks}
          @keydown=${(event: KeyboardEvent) => pickKey(event, picks)}><title>${cell.words}</title></rect>`;
      })}
    </g>`)}`}</svg></div>`;
}

/** The table in the calendar's place. */
export function calendarTable(cal: Calendar) {
  const { columns, rows } = cal.table;
  return html`<div class="scroll"><table class="moxi-table" data-part="calendar-table">
    <thead><tr>${columns.map((column) => html`<th class=${column.num ? "moxi-num" : ""}>${column.label}</th>`)}</tr></thead>
    <tbody>${rows.map((row) => html`<tr data-row=${row.key}>${row.cells.map((cell, i) =>
      html`<td class=${columns[i]?.num ? "moxi-num" : ""}>${cell}</td>`)}</tr>`)}</tbody>
  </table></div>`;
}

export const CALENDAR_STYLES = css`
  svg.cal { display: block; margin: 6px 0 2px; overflow: visible; }
  svg.cal text { fill: var(--moxi-text-faint); font-size: 10px; font-family: var(--moxi-font-sans); }
  svg.cal text.now { fill: var(--moxi-text); font-weight: 600; }
  svg.cal rect.today { stroke: var(--moxi-text); stroke-width: 1.5; }
  svg.cal rect[role=button] { cursor: pointer; outline: none; }
  svg.cal rect[role=button]:focus-visible { stroke: var(--moxi-accent); stroke-width: 1.5; }
  svg.cal .pk { fill: none; stroke: var(--moxi-text-dim); stroke-width: 1; }
`;
