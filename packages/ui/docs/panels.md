# Side panels on Home

Home can hold a panel on the left and one on the right. The shell draws a side only
while a section fills it. With no section installed, Home keeps the layout it has today:
no toggle, no strip, and no panel.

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
lies over the page and the column stays where it is. On the desk layout, whose column
narrows to its room, 600 px are enough.

With no side panel drawn, Home keeps its present rule. The column moves aside once the
window is 1100 px or wider, and on the desk layout once 600 px are left beside the panel.

While the options panel is open it covers the right side, its strip, and the right
toggle. The right toggle then does nothing, and so does `panels.open`. Closing the
options panel gives them back.

## Filling a side

A module fills a side with a block component that declares `panel`, `left` or `right`,
beside `place: "block"`. It may give an `order`, 0 to 999, lower first (500 when it gives
none), and an `icon`, one of `<moxi-ui-icon>`'s names, for its heading and its strip item;
any other name reads as none.
A block with `panel` takes no `home_as` and no required attribute; one that breaks this
is refused, with the reason on the Modules page. The shell places each panel block once
per visit to Home. It removes the block when you leave Home or the module goes.

A left section draws its rows in its own shadow root, under the heading the shell draws.
It sends `moxi-panel-section` with `{count, needs}` for its strip item: the count shows on
the strip, amber while `needs` is above 0.

A right section draws nothing. It sends `moxi-panel-feed` with `{tiles, items}`:

- `tiles`: the module's one tile, `{key, label, count, words, opens}`. `opens` is a
  filter, `needs`, `live` or `all`, or a shell path such as `/m/sessions/`. A detail that
  carries `tiles` replaces the module's tile.
- `items`: `[{key, at, kind, title, words, href, harness}]`. `at` is an ISO time, and the
  feed orders by it as given. `kind` is one of `question`, `decision`, `ask`, `build`,
  `landing`, `job`, `launch` and `ended`. `key` is unique in the module: an item joins
  what the module sent before, and replaces the item of its key.

## The right side

The right side shows count tiles over one feed. The first tile is Waiting on you, which
is the shell's own. Each right section adds its tile. The strip shows one item per tile.

Waiting on you counts what Home's count line counts: the items at `needs` 20 in the rows'
`moxi-home-row` reports. Home hands its rows' reports to the shell each time it draws,
and the shell keeps that one list. The tile, its strip item, the right toggle, the Needs
you filter and Home's `N need you` all show its length at the same change. The tile is
blank until a row has reported, then shows the number, 0 included. Under the number it
names the parts by each item's `noun`, `{one, many}`, such as `4 questions, 1 decision`;
items with no `noun` are counted as `other`. A row that could not be read is named
there in Home's words.

The feed holds the items of the last 24 hours, at most 100, newest first. All shows every
item. Live shows builds, landings, jobs and launches. Needs you shows Home's list, in
Home's order, each with the amber diamond, then the lines Home's list ends with. Three
or more items of one module and kind in one minute fold into one line, such as
`30 jobs started`. A click unfolds it. While the side is scrolled away from its top, new
items wait behind an `N new` button. Each line opens its `href`. Nothing is answered or
started from the panel.

`panels.open` puts the focus on the filter it opened, inside the side's scroller, so Page
Down and the arrow keys scroll it.
