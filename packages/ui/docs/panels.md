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

## Pins

A person can pin a thing, such as a work session, from any page. The shell keeps the
pins; a page that shows a kind of thing places the control that pins it. No shipped module
announces a kind yet, and no shipped page places the control, so nothing shows one today.

### The file

The pins are kept in `pins/pins.json` in the shell's state directory, which ui declares
as its store `pins`. The file is `{"version": 1, "pins": [{"kind", "key", "label",
"at"}]}`, in the order the pins were made or moved. `kind` is lower-case words joined by
hyphens, at most 32 characters. `key` is one line, not blank, at most 300: an id of the
thing within its kind, never a path on disk. `label` is one line, not blank, at most 200:
the words a page shows for it. Keys and labels must be valid UTF-8. `at` is when it was
pinned, in UTC. A pin is identified by its kind and key together. Any kind is kept,
announced or not, so a page may keep pins of a kind of its own. There is no limit on how
many are kept.

Every change locks the file, reads it and replaces it in one step. A file that is not
JSON, not this form, or of another version is set aside, as it is, beside it as
`pins.unreadable.json` (`pins.unreadable-2.json` and on when that name holds other
bytes), and the change starts from an empty list. One bad entry among good ones is left
out alone. When the file can't be read or written, nothing is overwritten and the change
is refused. A change made to the file by hand shows at the shell's next read or change.

### The routes and the topic

`GET /m/ui/api/pins` reads the file and answers `{pins, state, aside}`. `state` is `ok`;
`unreadable`, while the file is unreadable and no change has been made since; `aside`,
once an unreadable file was set aside since the shell started, with the copy's file name
in `aside` (else null); or `unavailable`, when the last read or change failed. No page
asks for it when it loads.

`POST /m/ui/api/pin` takes `act` (`add`, `remove` or `move`), `kind` and `key`, with
`label` for `add` and, for `move`, optional `before_kind` and `before_key` together. It
answers the whole new value. `add` puts a new pin at the end; one already there keeps its
place and its time and takes the new label. `remove` of a pin that isn't there changes
nothing. `move` puts the pin before the one `before_kind` and `before_key` name, or at the
end for none; when either is gone nothing changes. A bad key is a 400 that names it; a
file that can't be read or written is a 422: `The pins file can't be read or written.
Nothing was changed.` The act takes the session's cookie and key and a JSON body, as every
act of the shell's page does.

The topic `ui.pins` carries the same value, at once on joining and at each change, so
another tab, another browser and the phone hear a change with no reload.

### Declaring a kind

A module announces a kind of thing a person can pin with a block component that declares
`pin_kind`, and may give an `icon`, one of `<moxi-ui-icon>`'s names. The block takes no
`home`, `home_as` or `panel`, no attribute of it is required, and it declares the string
attributes `key` and `find`:

```python
COMPONENTS["session-pin"] = {
    "script": "session-pin.js", "title": "Work sessions", "doc": "A pinned work session",
    "contract": 1, "place": "block", "pin_kind": "work-session", "icon": "start",
    "attributes": {"key": {"type": "string", "doc": "the pin's key"},
                   "find": {"type": "string", "doc": "the text to find sessions by"}},
}
```

With `key` set, the component draws the row of that one pin. With `find` set, and no
`key`, it is asked what can be pinned that fits the text in `find`. A block that breaks
these rules is refused, with the reason on the Modules page. When two modules announce one
kind, the first by module name stands.

### The calls and the control

`/m/ui/client.js` exports three calls. `pins(fn)` calls `fn` with the list of pins now and
at every change, and gives the function that ends it. `pin(kind, key, label)` and
`unpin(kind, key)` resolve with `{ok, text}`. A refusal gives its words in `text`. If the
shell gives no answer, `text` says `No answer from the shell. Look whether it is pinned
before you try again.` A server error also asks you to check the pin before trying again.
All callers of a tab share one subscription to `ui.pins`. They also hear an act's answer
if no push arrived while the request was out. The calls show nothing themselves.

`pin()` and the control shorten stored labels over 200 characters to the first 199
characters followed by an ellipsis. The control uses the full label in its accessible
name. A key over 300 characters leaves the control empty.

`<moxi-ui-pin kind key label>` is one quiet button in a row: `Pin`, or `Pinned` while the
thing is pinned, named `Pin <label>` or `Unpin <label>`, and the same width in both
states. `Pinned` always shows. `Pin` shows while the control is hovered or has keyboard
focus, on a device without hover, and where the page asks, as its opacity is
`var(--moxi-pin-shown, 0)`:

```css
.row:hover { --moxi-pin-shown: 1; }
```

After pinning, a toast says `Pinned <label>.` with `Undo`. Unpinning shows none, and a
refusal shows its words. A press on the control does not reach the row around it, and
`toggle()` does what a press does. It draws nothing, and asks for nothing, while no
installed module announces its kind, unless it carries `own`: then the page that placed it
shows that kind's pins itself.

### On the phone

The phone reads the pins, through `GET /m/ui/api/pins` and the topic, and changes none:
the act is not on the gateway, and the control draws nothing there. Each label reaches the
phone with every path in it cut to its last folder name; a key goes as it is.
