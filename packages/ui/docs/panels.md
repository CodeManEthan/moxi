# Side panels on Home

Home can hold a panel on the left and one on the right. The shell draws a side only
while a section fills it. With no section installed, Home keeps the layout it has today:
no toggle, no strip, and no panel. No installed module fills a side yet.

The top line stays the full width of the window. Under it, the window is the left side,
the page, and the right side. Each of those scrolls on its own. The left toggle reads
Pinned. The right reads Needs you, and while something is waiting it shows that count in
the amber the theme uses for what waits on you.

## Open and closed

A side is open or closed. Closed, it leaves a strip 44 px wide, the theme's
`--moxi-strip-width`. The strip is a toolbar named after its side. It is one tab stop.
The arrow keys move between its items and wrap at the ends. An item's words show beside the
strip while the pointer is on it or it has the focus. A count above 999 reads `999+` on
the strip, and in full in those words. Enter, or a click, opens
the side at that item. The two sides open and close on their own.

The left side's width is 280 px, and a drag keeps it between 220 and 400. The right
side's width is 340 px, between 280 and 480. The strip stays 44. The inner edge is a
separator you can focus: an arrow key moves it 16 px, and a double-click puts the
default width back.

## The page area

A docked side takes its width off the window. A closed side takes 44 px. A side that
lies over the page takes nothing. The page area is what remains. The room a column gets
is the page area less 64 px, 32 px of gutter at each side. A page names its own width.
Its column is centred in the page area, at that width or the room, whichever is smaller.
Home names 680 px, and 1120 px where it draws its desk layout.

From 1024 px up, a side docks while the page area stays at least 560 px. When docking
both would leave less, the right side lies over the page. It has no backdrop there, and
Escape or a click outside closes it to its strip. This is the same after you open the
second side, when both were saved open, and after the window narrows or you drag an
edge. From 721 px to 1023 px, both sides start closed, whatever was saved. An opened
side lies over the page, with a dim backdrop. At 720 px and under, Home shows no panels
and no strips, and it keeps its rows.

With nothing saved, a window of 1024 px or wider opens the left side and closes the
right. Under 1024 px the saved open state is not applied. Each side's open state and
its width are kept in the browser, under the one item `moxi-ui-panels`. When the page
cannot read that item, it uses the defaults above.

The panels are on Home, including an address that opens Home's box. Every other route,
and Home opened in its own window, draws none.

## Asking the right side

`/m/ui/client.js` exports `panels`.

`panels.shows(section)` is true only while the right side is open and docked on Home,
the launch box's options panel is not over it, and the side is showing that section.
`section` is `"needs"`, `"live"`, or `"all"`. `needs` counts only at its own filter.
`live` counts at `live` and at `all`. `all` counts only at `all`. It answers at once,
from the shell's own state.

`panels.open(section)` opens the right side at that filter and moves the focus there.
It returns false, and does nothing, when the right side is not there, the window is
720 px or under, or the options panel is open.

The window event `moxi-panels-shown` fires when any answer of `shows` changes. The
detail is `{section, shows}`.

On a route without the panels, `shows` returns false and `open` does nothing.

## The launch box's options panel

The options panel still sends `moxi-home-side` with its width, and that contract is
unchanged. While the side panels are drawn, Home reserves the part of that width the
right side does not already cover. The reserve is 0 when the side covers the panel or
when the panel is closed. The column centres in the page area less that reserve. It
moves only while at least 700 px of the page area remain. Otherwise the options panel
lies over the page and the column stays where it is.

With no side panel drawn, Home keeps its present rule. The column moves aside once the
window is 1100 px or wider.

While the options panel is open it covers the right side, its strip, and the right
toggle. The right toggle then does nothing, and so does `panels.open`. Closing the
options panel gives them back.
