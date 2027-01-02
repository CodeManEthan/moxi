// kitStyles: the kit's drawing of what no element draws, one stylesheet a page adds to its
// own shadow root (a Lit page puts it first in its `static styles`). It draws only through
// the theme's `--moxi-*` tokens and holds no colour of its own.
//
// Its classes, each `moxi-` and a name:
//
// - the page: `.moxi-page`, the page's column, `--moxi-page-width` wide and centred;
//   `.moxi-header` with `.moxi-title` (24 px), `.moxi-summary` (one dim line, a `<b>` in it
//   in the text colour) and `.moxi-header-acts` at the right; `.moxi-toolbar`, one row of
//   controls that wraps rather than cut one.
// - a section: `.moxi-section`, its `.moxi-section-head` (an `<h2>`, an icon before its words
//   in the dim colour, then a `.moxi-chip.moxi-count`, a `.moxi-note` and `.moxi-section-acts`),
//   and `.moxi-box`, the one box its content sits in. The box is the size container its
//   table's container queries read, and clips nothing.
// - a table: `.moxi-table` on the element with `role="table"`, which sets
//   `--moxi-row-columns` for its rows of `<moxi-ui-row layout="table">`; `.moxi-labels`, its
//   label row of `role="columnheader"` cells, which adds the chevron's 36 px column itself
//   and is not drawn at 720 px and under; `.moxi-group`, a group's heading row. A plain
//   `<table class="moxi-table">` is drawn in the same look. `.moxi-num` right-aligns a
//   number in tabular figures. In a `.moxi-box` the table's first child is rounded at the
//   top and its last at the bottom, so an open or tinted row keeps the box's corners. On
//   the stacked card, at 720 px and under, a cell with `data-label` shows that label before
//   its content.
// - `.moxi-state`, a plain mark and its state word; `.moxi-need`, the words of a row that
//   needs the person, at 600.
// - `.moxi-chip` (with `.moxi-count`, or `.moxi-waiting` at 600), `.moxi-button` (with
//   `.moxi-primary`, `.moxi-quiet` or `.moxi-small`), `.moxi-tile`, `.moxi-link` and
//   `.moxi-visually-hidden`.

export const KIT_CSS = `
.moxi-page { box-sizing: border-box; max-width: var(--moxi-page-width); margin: 0 auto; padding: var(--moxi-space-6);
             color: var(--moxi-text); font-family: var(--moxi-font-sans); font-size: var(--moxi-font-size); }
.moxi-header { display: flex; flex-wrap: wrap; align-items: flex-end; justify-content: space-between;
               gap: var(--moxi-space-3) var(--moxi-space-5); margin-bottom: var(--moxi-space-5); }
.moxi-header > :first-child { min-width: 0; }
.moxi-title { margin: 0; font-size: var(--moxi-font-size-xl); font-weight: 600; line-height: 1.25;
              overflow-wrap: anywhere; }
.moxi-summary { margin: var(--moxi-space-1) 0 0; color: var(--moxi-text-dim); font-size: var(--moxi-font-size);
                overflow-wrap: anywhere; }
.moxi-summary b { color: var(--moxi-text); font-weight: 600; font-variant-numeric: tabular-nums; }
.moxi-header-acts, .moxi-section-acts { display: flex; flex-wrap: wrap; align-items: center; gap: var(--moxi-space-2); }
.moxi-toolbar { display: flex; flex-wrap: wrap; align-items: center; gap: var(--moxi-space-2);
                margin-bottom: var(--moxi-space-5); }
.moxi-toolbar input { box-sizing: border-box; height: 36px; min-width: 0; padding: 0 var(--moxi-space-3);
                      border: 1px solid var(--moxi-border-strong); border-radius: var(--moxi-radius);
                      background: var(--moxi-bg-raised); color: var(--moxi-text); font: inherit; }
.moxi-toolbar input:focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: 1px; }

.moxi-section { margin: 0 0 var(--moxi-space-6); min-width: 0; }
.moxi-section-head { display: flex; flex-wrap: wrap; align-items: center; gap: var(--moxi-space-2) var(--moxi-space-3);
                     margin-bottom: var(--moxi-space-3); }
.moxi-section-head h2 { display: inline-flex; align-items: center; gap: var(--moxi-space-2); margin: 0;
                        font-size: 15px; font-weight: 600; line-height: 20px; }
.moxi-section-head h2 moxi-ui-icon { color: var(--moxi-text-dim); }
.moxi-section-acts { margin-left: auto; }
.moxi-note { color: var(--moxi-text-dim); font-size: var(--moxi-font-size-sm); }
.moxi-box { box-sizing: border-box; min-width: 0; container-type: inline-size; overflow: visible;
            border: 1px solid var(--moxi-border-strong); border-radius: var(--moxi-radius-lg);
            background: var(--moxi-bg-raised); }

.moxi-table { min-width: 0; font-size: var(--moxi-font-size); }
.moxi-labels { display: grid; grid-template-columns: var(--moxi-row-columns, minmax(0, 1fr)) 36px; align-items: center;
               min-height: 32px; border-bottom: 1px solid var(--moxi-border-strong); background: var(--moxi-bg-sunken);
               border-radius: var(--moxi-radius-lg) var(--moxi-radius-lg) 0 0; }
.moxi-labels > *, table.moxi-table th { min-width: 0; padding: var(--moxi-space-2) var(--moxi-space-3);
               color: var(--moxi-text-dim); font-size: var(--moxi-font-size-xs); font-weight: 600; text-align: left;
               text-transform: uppercase; letter-spacing: 0.04em; overflow-wrap: anywhere; }
.moxi-group { display: flex; align-items: center; gap: var(--moxi-space-2); min-height: 34px;
              padding: 0 var(--moxi-space-3); border-bottom: 1px solid var(--moxi-border); background: var(--moxi-bg-sunken);
              font-weight: 600; }
.moxi-box > .moxi-table > :first-child { border-radius: var(--moxi-radius-lg) var(--moxi-radius-lg) 0 0; }
.moxi-box > .moxi-table > :last-child { border-bottom-left-radius: var(--moxi-radius-lg);
                                       border-bottom-right-radius: var(--moxi-radius-lg); }
.moxi-group > * { display: flex; align-items: center; gap: var(--moxi-space-2); min-width: 0; }
.moxi-num { text-align: right; justify-self: stretch; font-variant-numeric: tabular-nums; }
.moxi-labels > .moxi-num { text-align: right; }
table.moxi-table { width: 100%; border-collapse: separate; border-spacing: 0; }
table.moxi-table thead th { background: var(--moxi-bg-sunken); border-bottom: 1px solid var(--moxi-border-strong); }
table.moxi-table thead th:first-child { border-top-left-radius: var(--moxi-radius-lg); }
table.moxi-table thead th:last-child { border-top-right-radius: var(--moxi-radius-lg); }
table.moxi-table td { height: var(--moxi-row-height); padding: var(--moxi-space-2) var(--moxi-space-3);
                      border-bottom: 1px solid var(--moxi-border); color: var(--moxi-text-dim); overflow-wrap: anywhere; }
table.moxi-table td:first-child { color: var(--moxi-text); }
table.moxi-table tbody tr:last-child td { border-bottom: 0; }
table.moxi-table tbody tr:hover td { background: var(--moxi-bg-hover); }
table.moxi-table .moxi-num { text-align: right; }

.moxi-state { display: inline-flex; align-items: center; gap: 6px; }
.moxi-need { color: var(--moxi-text); font-weight: 600; }

.moxi-chip { display: inline-flex; align-items: center; box-sizing: border-box; min-height: 22px; padding: 0 8px;
             border: 1px solid var(--moxi-border); border-radius: 11px; background: var(--moxi-bg-raised);
             color: var(--moxi-text-dim); font-size: var(--moxi-font-size-xs); font-variant-numeric: tabular-nums; }
.moxi-chip.moxi-count { border-color: transparent; background: var(--moxi-bg-sunken); }
.moxi-chip.moxi-waiting { color: var(--moxi-text); font-weight: 600; }

.moxi-button { display: inline-flex; align-items: center; justify-content: center; gap: 6px; box-sizing: border-box;
               min-height: var(--moxi-control-height); padding: 0 var(--moxi-space-3);
               border: 1px solid var(--moxi-border-strong); border-radius: var(--moxi-radius);
               background: var(--moxi-bg-raised); color: var(--moxi-text); font: inherit;
               font-size: var(--moxi-font-size-sm); text-decoration: none; cursor: pointer; }
.moxi-button:hover { background: var(--moxi-bg-hover); }
.moxi-button:focus-visible, .moxi-link:focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: 1px; }
.moxi-button.moxi-primary { border-color: var(--moxi-accent); background: var(--moxi-accent); color: var(--moxi-on-accent); }
.moxi-button.moxi-quiet { border-color: transparent; background: none; color: var(--moxi-text-dim); }
.moxi-button.moxi-quiet:hover { background: var(--moxi-bg-hover); color: var(--moxi-text); }
.moxi-button.moxi-small { min-height: 26px; padding: 0 var(--moxi-space-2); }
.moxi-link { color: var(--moxi-accent); text-decoration: none; }
.moxi-link:hover { text-decoration: underline; }

.moxi-tile { box-sizing: border-box; min-width: 0; padding: var(--moxi-space-4); border: 1px solid var(--moxi-border-strong);
             border-radius: var(--moxi-radius-lg); background: var(--moxi-bg-raised); overflow-wrap: anywhere; }
.moxi-tile .moxi-figure { display: block; font-size: var(--moxi-font-size-figure); font-weight: 600; line-height: 1.2;
                          font-variant-numeric: tabular-nums; }
.moxi-tile .moxi-label { color: var(--moxi-text-dim); font-size: var(--moxi-font-size-xs); text-transform: uppercase;
                         letter-spacing: 0.04em; }

.moxi-visually-hidden { position: absolute; width: 1px; height: 1px; margin: -1px; padding: 0; border: 0;
                        overflow: hidden; clip-path: inset(50%); white-space: nowrap; }

@media (max-width: 720px) {
  .moxi-page { padding: var(--moxi-space-4); }
  .moxi-labels { display: none; }
  [slot="cell"].moxi-num { text-align: left; }
  [slot="cell"][data-label]:not(:empty)::before { content: attr(data-label); margin-right: var(--moxi-space-2);
      color: var(--moxi-text-faint); font-size: var(--moxi-font-size-xs); font-weight: 400; text-transform: uppercase;
      letter-spacing: 0.04em; }
}
`;

/** kitStyles as a stylesheet of the document it is made in. */
export function kitSheet(): CSSStyleSheet {
  const sheet = new CSSStyleSheet();
  sheet.replaceSync(KIT_CSS);
  return sheet;
}
