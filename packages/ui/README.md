# moxi-ui

The browser shell: one origin for every module's page. It runs one process, the shell,
which listens on `127.0.0.1` and `[::1]` on one port (8460 by default), signs the browser
in with a one-use ticket from `moxi ui open`, and serves each module's page under
`/m/<module>/`.

## Using the shell

Linux, Python 3.12 or later, and [uv](https://docs.astral.sh/uv/), with a browser on the
same machine (or one that reaches it through an SSH forward). ui also has macOS and
Windows code, and the repository's CI runs its browser tests there without gating, but
nobody runs ui there yet: treat both as untested.

```sh
uv tool install moxi
moxi install ui
moxi ui open
```

The first line installs `moxi`, Moxi's core, which provides the `moxi` command; the
second adds the shell beside it. A module shows a page only when it has one: the modules
with a `ui` extra, such as services, projects, loadout and the launcher. To install the
shell with a module, pass `--with ui`, as in `moxi install services --with ui`.
The repository's README, at
[CodeManEthan/moxi](https://github.com/CodeManEthan/moxi), lists the modules.

| `moxi ui` | what it does |
|---|---|
| `open [--print] [--no-browser]` | makes sure a shell of yours holds the port, then opens the browser on a one-use sign-in link, good for 5 minutes; `--print` prints the link instead, for an SSH forward or a browser elsewhere |
| `serve` | runs the shell in the foreground until stopped |
| `status [--json]` | whether the shell runs, its listener, and each page server's state |
| `stop` | stops the shell; under its socket unit the next connection starts it again |
| `signout` | ends every browser session the shell holds |
| `gateway ...` | the UI on your phone (below) |

**How the shell runs.** `moxi install ui` gives the shell to your system's supervisor. On
Linux a systemd user socket unit holds port 8460 on `127.0.0.1` and `[::1]`, so the shell
starts on the first browser connection, and stops again after 15 minutes with nothing
open (`idle_s`, 900 seconds); the socket keeps the port meanwhile, so no other program can
take it. launchd does the same on macOS, and on Windows a logon task starts the shell at
every logon. While the gateway is on, the shell also starts at login. The shell starts
each module's page server on the first request for its page.

**Settings** (`moxi config ui`): `port` (8460), `idle_s` (900), `theme.mode` (`system`,
`light` or `dark`), `theme.palette` (`plain` or `midnight-neon`), `panels.keys` (on: the
side panels' keys), and the gateway's
`gateway.enabled` (off) and `gateway.port` (8461).
A change to `port` takes effect once `moxi install ui` rewrites the unit.

**Environment.** ui owns two variables. `MOXI_UI_LOCKED_SETTINGS`, read from the shell's
environment, names the settings its pages may not change for that run. Its value is a list
of full keys, `<module>.<key>` (`ui.gateway.port`, `moxi.<key>` for the core's), separated
by commas or spaces. An entry locks the key it names and every key under it, so
`ui.gateway` locks both gateway keys and a module's name alone locks all of its settings.
A key above a locked one is refused too, since writing a table would replace the entry it
holds; the other entries of that table can still be changed.
The Settings page shows a locked field read-only with `Locked for this run of the shell.`,
and the shell answers a write to one with a 422 before any command runs. Unset or empty,
it locks nothing. It guards the shell's pages only: `moxi config set` in a terminal and an
edit of the file still change the key, and the variable holds no value for it.

`MOXI_UI_PERSON` is an internal hand-off, not a setting. Settings removes any inherited
value from an unmarked write child and sets it to `1` only on its own `moxi config set`,
`unset` or `answer` child for a request from a person-marked session. Read children never
receive a value added by Settings. Turning a module's timer or daemon on needs that mark:
from a page not signed in with `moxi ui open` at the operator's own terminal, that change is
refused and says why, and every other change of the same save is still made.

## The Settings page

Settings, at the right of the top line, opens `/m/ui/settings`: every installed module's
settings and the core's, one module at a time, read and written only through `moxi
config`. Its header says how many modules are listed and, once every one is read, how
many settings differ from their defaults; under it is the find field.

- **The list.** Two groups: `Core and shell` (the core, `moxi`, and ui), then `Modules`,
  every other module with settings, A to Z. Beside each, how many of its settings are
  changed from the default; at the foot, `All changed` with the total, which opens every
  changed setting in one view. The list stays in sight as the page scrolls.
- **A module's settings.** Its name, how many are changed, and the file it is kept in, then
  its settings in one box: each by its plain label and its dotted key, a dim line where it
  needs one, and its control at the right. A module's schema can mark a few settings to
  show first; the rest wait behind `More`, the box's foot. A changed setting has an edge at
  its left and says its default, with `Reset` where the file holds it.
- **A module's table.** A table a module keeps in a file of its own (the launcher's
  `Launch defaults`) is a section of its own after the module's other settings and their
  `More`, under its title and one line, and the foot names its file. A row may carry
  the module's words for what its value meets, and a row the module can only remove shows
  its value with `Reset` alone. A file that can't be read locks only its own rows.
- **Install choices.** Change a settled or answered choice with its switch, then press
  Save. While the removal guard is settled off, it shows `suggested on`. A choice still
  open shows the suggested On or Off answer. Press `Confirm` to record your answer.
  When a choice is still open, the shell shows `N install choices to review` before the
  page and links to the first module with a choice to review.
- **Save.** Nothing is written until Save, except an install choice's `Confirm`, which
  answers it at once. Save writes the shown module's changes, each as its own
  `moxi config set` or `unset`, and says what was saved and when each change applies. A
  change that can hurt is asked about first. A setting changed since the page read it is
  not overwritten: the page says so, and Save again writes yours. Leaving with changes not
  saved asks first. While a change is held the Save line stays at the window's foot.
- **Find**, above the list, searches every module's settings by name, key, description
  and value, and each result can be changed where it is.
- **ui's Phone group**, a section after ui's settings while the gateway extra is installed: whether phones can reach the
  gateway, its port, the paired phones with `Revoke`, `Pair a phone` and the audit log.
  Phone access itself is turned on and off at the terminal, with `moxi ui gateway enable`
  and `disable`; no page changes it.

A module's schema decides how its settings look on the page with page fields (`label`,
`line`, `common`, `group`, `unit`, `choices`, `pick`, `hurts`, `terminal`, `elsewhere`;
the core's README lists them). [docs/settings.md](https://github.com/CodeManEthan/moxi/blob/moxi-ui-v0.2.10/packages/ui/docs/settings.md)
says what each does on the page, what a save does, and the page's routes. The page is not
on the phone.

## The Modules page

Modules, in the band's setup group, opens `/m/ui/modules`: what is wrong, then every
installed module, then what you could add. It reads the doctor run the shell keeps, the
installed modules as `moxi modules --json` lists them, and the local catalogue. Its
header counts what is installed, failing and warning, with `checked <time>` and
`Check again` at the right.

- **Health.** The line Home's Health row says, with its mark. Under it, each failing check
  as a failure notice and then each warning as a waiting notice, in the doctor's order: its
  `problem` sentence (its detail when it gives none), its module, name and, under a sentence,
  its detail, and its fix: `fix_words` dim before `fix_command` in mono with `Copy`, which
  copies the command alone; words with no command in the text colour, with nothing to copy;
  and a ready-made `fix` as before, to copy. Past five, the warnings fold into one line that
  names their modules. A row a module marks with `needs` (a part that isn't installed) is
  never shown or counted.
- **Installed.** One table: the core and every installed module, one row each, with its
  short line (`SHORT_SUMMARY`; its summary when it has none), its verdict from the kept run (`2 checks failing`, `1 warning`, `5 checks
  pass`, `not checked yet` for a module installed after the run) after its mark, and its
  version. Failing rows come first, then warnings, then the rest by name. In a narrow
  window the table leaves out the summary, then the version, and the opened row says them
  (the whole summary always, when the table shows a short line);
  at a phone's width each row is a card. The chevron at a row's end opens, under the row, its checks with
  `Check <name>`, which runs the doctor for that module alone and shows its answer in the
  row; the checks not in use; on ui's row its page servers; the modules it requires and the
  ones that use it; its page, or for a module with no page `No page of its own: <words> on
  <page>` when an installed module whose page it names in `SHOWN_ON` places that page, and
  `Settings › <name>`; and last its Components, whose `Show`
  places the module's blocks.
- **Could add.** Folded, and shown only when there is something: each module in the
  catalogue that isn't installed, with its summary, what each installed module says it
  brings, its install line, and `also installs a, b and c` when installing it brings
  modules that aren't installed, and each extra of an installed module that isn't installed, each with its
  install line and `Copy`. No button installs anything.

Each piece has an address: `modules/<name>` opens that module's row (`moxi` is the core),
`modules/<name>/checks` with every check shown, `modules/<name>/components` with its blocks
placed, `modules/ui/servers` with the page servers shown, and `modules/add` shows Could add.
An address naming a module that isn't installed opens the page with
`<name> isn't installed here.` at its foot.

On the phone the page is read-only: each problem as one line, the module's checks as counts,
and its Components; no fix, `Copy`, `Check again`, links or Could add.

The page reads `GET /m/ui/api/modules` (the topic `ui.modules`), `GET /m/ui/api/checks`
(the topic `ui.checks`) and `GET /m/ui/api/catalogue`, which the phone can't reach:
`{at, error, modules: [{name, summary, install, state, brings}]}`, each catalogue module
with its state here (`present`, `broken` or `absent`) and `brings`, the sorted names of the
modules its install also brings that aren't installed (null when the catalogue doesn't
say). A check row carries `problem`, `fix_words` and `fix_command` when its module gives
them, null otherwise, and through the gateway always null; each module in the listing
carries `short_summary` and `shown_on`, and the core its `short_summary`. The shell reads
the catalogue with `moxi modules --available --json` beside each read of the listing,
never with `--refresh`, so it touches no network; a failed read keeps the last good rows
with its reason in `error`.

## The band of pages

The top line is 52 px tall (40 px at a phone's width) with one edge under it, and every
line shown under it (the band, the review line, a notice) has one edge of its own under
it, never two together. The band lists every page by name under the top line, the day's
pages first and the setup pages after; the current page is in the accent, underlined
wider than a phone, and each name keeps the width it has as the current page, so the band
wraps the same on every page. While it is shown it takes room there and the page moves down under
it, so none of the page is under it. Wider than a phone (above 720 px) it is shown until
you hide it: the current page's name in the top line hides it and shows it again, the
browser keeps that choice in its `localStorage` item `moxi-ui-band`, and a pick, Escape
or a click on the page leaves it as it is. At a phone's width it starts hidden on every
page: the page's name opens it and a pick hides it again, and that open and close is not
kept. Wider than a phone, Escape, a click on the page and a focus moving away leave it as
it is, the list keys stay with the page, and Tab walks it in the document's order, after
the top line. At a phone's width the opened band closes on Escape, which gives the focus
back to the page's name, on a click outside the top line and the band, and on a focus you
move outside them; while it is open the list keys are quiet, and Tab goes from the page's
name to the band's first name and from its last to Settings. The window form has no
band.

On the phone the band ends with its foot: `This phone is <name>`, the name the phone was
paired under, read once from `/gw/phone` as the page loads, and `Sign out`. With no name
from it the foot is `Sign out` alone. Settings is not on the phone, so Tab goes from the
band's last name to `Sign out`, and from it closes the band.

`Sign out` posts `/api/signout`. On a 200, or a 403 for a session already ended, the page
goes to the gateway's sign-in page; on any other answer the band stays open with a dim
line under it: `Not signed out: no answer from the computer.`, `Not signed out: Moxi on
<computer> has no address for phones right now.` for a 503, or `Not signed out: the
computer answered <status>.`

## A module's page in the band

A module's component named `page`, with `place: "page"`, is a name in the band of pages
under the top line. Its `group` is `daily` (the pages of a day's work) or `setup`, and its
`order`, from 0 to 999, is its place in the group, lower first; a wrong or absent one reads
as `setup` and 500. `band_unless`, a list of module names, takes the page out of the band
while any of those modules is installed: another page then shows what it shows, and its
address still opens it. turns' `Live sessions` names sessions this way.

`phone_needs`, a list of module names, says the page is one a paired phone reads, once its
module has reviewed what the page's routes mark: the list names the modules beside its own
that its phone screen is made of, their reads and their acts, and an empty list names none.
A page without it, or with a value that is not a list of module names, stays off the
phone. The Modules page's value works out two facts on each module's row from it:
`has_phone_page`, when the page is placed and the gateway reaches a read that is no stream
of its module and of every module the list names, and `has_phone_acts`, when it has that
and one of those modules has an act the gateway reaches. ui's own page says `[]`: Home and
the Modules page read only what the gateway carries.

On the phone the band holds only the pages whose row says `has_phone_page`, Home and
Modules by ui's own row, in the desk's groups and order; a group left empty takes no
place. A page of an installed module that isn't the phone's is not placed there: the top
line names it, and the panel says `<title> opens at the desk, on the computer's Moxi
page.` with a link to Home.

## A module on Home

Home, at `/m/ui/`, shows one main piece and a row per module with something to report.
An address that opens Home's box is Home too: `/m/ui/box/<state>/<id>`, where the state is
`resume`, `name`, `project`, `seat`, `preset`, `again`, `edit-seat`, `edit-preset` or
`edit-helper`, and the empty sheets `/m/ui/box/new/project-preset`, `/m/ui/box/new/helper`
and `/m/ui/box/new/helper/<id>`. The main piece reads which one and opens on that session,
name, project, preset, earlier launch or side sheet. Box paths use a tilde and two hex digits per
escaped UTF-8 byte, as in `/m/ui/box/name/ops~2F2`. A module takes a seat there by announcing a component with
`home_as` (`"main"`, `"row"`, `"facts"`, or a section of the desk: `"agents"`,
`"projects"`, `"tools"` or `"log"`) and an `order`; a row component reports its line with a
`moxi-home-row` event and Home draws it. The report may also carry `items`, what needs the
user, `figures`, the row's counts and meters, `also`, a line about what it holds that isn't
counted, and `unread`, when it couldn't read what it reports from. A facts component draws
nothing: it reports facts about sessions or harnesses with a `moxi-home-facts` event, and
Home hands them, by key, to the rows and sections whose `about` names that kind. On the
desk, once a `tools` component is installed, Home is the desk layout: a count line of what
runs and what needs the user, whose button opens the counted items in place, then the main
piece and the sections; the phone, and a desk without one, keep the rows. A main piece that opens a panel at the window's right edge sends
`moxi-home-side` with the panel's width, and Home moves its column aside. [docs/home.md](https://github.com/CodeManEthan/moxi/blob/moxi-ui-v0.2.10/packages/ui/docs/home.md)
has the fields, how rows are ordered and opened, the items and figures, the facts join,
the desk layout and its count line, the `needs` and `order` scales and the side panel's event.

Home can also hold a panel on the left, Pinned, and one on the right, Needs you. A side
is drawn while a section fills it. With no section installed, Home keeps the layout it
has today. With one, each side opens and closes to a 44 px strip, and the page's column
centres in the room the sides leave. `panels` in `/m/ui/client.js` answers whether the
right side is showing a section and opens it there. Outside a text field, `[` opens or
closes the left side, `]` the right, `\` closes both or brings back what was open, and
`P` pins or unpins the focused row; `panels.keys` off turns the four off.
[docs/panels.md](https://github.com/CodeManEthan/moxi/blob/moxi-ui-v0.2.10/packages/ui/docs/panels.md)
has the widths, what is kept, the keys, and the call.

While a module announces a kind of pin, the left side is there with a Pinned section at
its top: the pins in their order, `Pin` to find more, Alt+Up and Alt+Down or a drag to put
them in another order, and `Remove`. Each pin's row is drawn by its kind's block, and the
closed side's strip shows an item for each pin with its state and its count. The section
hears the pins on the push stream. The phone mounts no side panel, so it shows no pins
and changes none.

## The row of a list

`<moxi-ui-row>` is the two-line row a list page draws: a name, where it is and a fact at
the right end, with any act of line one after it; under them a leading phrase, a time,
what was last said and the row's acts;
and an opened state for content under the row. `/m/ui/client.js` defines it, so a page
places it with attributes and bundles nothing. It draws nothing for an attribute that is
unset, and a row opens by its lines only when it carries `toggles`. Every row but the last
in its parent draws a 1 px `--moxi-border` bottom divider; leave a hidden row out of the
list rather than hiding it with `hidden`, so the last shown row draws no divider beside
the list's own bottom edge.
[docs/row.md](https://github.com/CodeManEthan/moxi/blob/moxi-ui-v0.2.10/packages/ui/docs/row.md)
has every attribute, the slots and the `moxi-row-toggle` event.

## A table whose rows open

With `layout="table"`, `<moxi-ui-row>` is a row of a dense table: one line per row in
aligned columns, a chevron at the right end that is the row's one control, the problem
line under a row in trouble, and what the row opens under it. To a reader, by eye or by
screen reader, it is one table with one control per row; a cell holds whatever the page
puts in it.

```html
<section class="moxi-section" aria-labelledby="runs">
  <div class="moxi-section-head"><h2 id="runs"><moxi-ui-icon name="session"></moxi-ui-icon> Runs</h2></div>
  <div class="moxi-box">
    <div class="moxi-table" role="table" aria-labelledby="runs"
         style="--moxi-row-columns: minmax(0, 2fr) minmax(0, 2fr) 80px">
      <div class="moxi-labels" role="row">
        <div role="columnheader">Name</div><div role="columnheader">State</div>
        <div role="columnheader" class="moxi-num">Count</div>
        <div role="columnheader"><span class="moxi-visually-hidden">Open</span></div>
      </div>
      <moxi-ui-row layout="table" toggles name="atlas" note="The last read failed.">
        <div slot="cell" role="cell">atlas</div>
        <div slot="cell" role="cell" data-label="State"><span class="moxi-state">
          <moxi-ui-mark plain state="running"></moxi-ui-mark> working</span></div>
        <div slot="cell" role="cell" class="moxi-num" data-label="Count">12</div>
        <p>What the row opens.</p>
      </moxi-ui-row>
    </div>
  </div>
</section>
```

- **The cells are the page's.** Each child with `slot="cell"` and `role="cell"` is one
  column, in order; an empty one is still there. They stay in the page's own shadow root,
  so its styles and `kitStyles` reach them. The row reads only `name` (for the chevron's
  name), `note`, `toggles` and `open`; the two-line form's other attributes and act slots
  draw nothing in it.
- **The columns** are `--moxi-row-columns`, set on the table, which each row and the label
  row read; each row is a grid of its own, so give each column a fixed length or
  `minmax(0, <n>fr)`, never a size taken from its content. The row and the label row add
  the chevron's 36 px column. Under 960 px, a container query on the box sets fewer columns
  and hides the cells and labels that go, lowest priority first.
- **One control.** With `toggles`, the chevron is a button named `Open <name>` or
  `Close <name>`, the row's only tab stop and the only element with `aria-expanded`. It and
  a click on the line send `moxi-row-toggle`; a click that starts on a link, button or
  field in a cell, or ends a text selection, sends nothing. The page sets `open`.
- **The card.** At 720 px and under the label row is not drawn and each row stacks into a
  card, a cell a line, with the chevron at the right of the first. A cell whose value says
  nothing without its column's name carries that name in `data-label`: `kitStyles` prints
  it before the cell's content on the card. The page sets it; the row knows nothing of it.
- **Marks.** A cell's state is a plain mark and its word (below), and a row waiting on
  the person gets the amber diamond beside its heavier words (`.moxi-need`).

A table whose rows don't open is a plain `<table class="moxi-table">`, which `kitStyles`
draws in the same look; it keeps its own markup, sort buttons and phone form.

## The rail of steps

`<moxi-ui-rail>` is a line of step markers: each `<moxi-ui-mark>` child is one step, drawn
in one of eight shapes with a short word under it, and the line runs solid through what is
settled, up to where the work is, and dashed after. Done, waiting on you and failed take a
green, an amber and a red, from the theme's `--moxi-state-*` tokens, in every colour set;
the rest stay ink and grey. A mark flagged `moving` draws a pulsing ring round its marker
and one flagged `stalled` a still dashed ring with a pause sign, so a page can show which
step is being worked and which is left; with the reduced-motion setting the moving ring
holds still. `/m/ui/client.js` defines it, so a page places it with attributes and
bundles nothing. A marker is a button that sends `moxi-rail-mark` with the mark's `key`,
and the page sets `open` on the mark while it shows that step; its hover title is its
accessible name. A small rail is a picture for a card, and a vertical one stacks the steps
for a phone.
[docs/rail.md](https://github.com/CodeManEthan/moxi/blob/moxi-ui-v0.2.10/packages/ui/docs/rail.md)
has every attribute, the line's rule, the event, widths and looks.

A mark also stands alone before a state word in a row: `<moxi-ui-mark plain
state="...">` draws its state's shape alone, inline, about 8 px in an 11 px box, with no
button, line, word or count, hidden from assistive tech since the word beside it says
the state. A row's states are `running` (a filled dot in a soft ring), `scheduled` (a
ring round a dot), `idle` (a ring), `held` (two bars) and `off` (a dashed ring), and a
step's `done`, `yours` and `failed`, which keep their green, amber and red. Only those
three take a colour, so a row's state reads in greyscale too.

## Empty states and notices

`<moxi-ui-empty icon="service" line="No services yet" detail="...">` is what a section
with nothing in it draws, in the section's place: one box on `--moxi-bg-sunken` with the
section's icon in a 40 px ring, the bold line saying what is empty, the dim line saying
what shows here and when, and the page's act if it puts one in the `act` slot; with none,
no act is drawn. It is for empty data only: a missing module or fact still draws nothing.

`<moxi-ui-notice kind="failure" summary="..." cause="..." more="Show the 3 reads">` is one
framed line for a failure: the problem icon in `--moxi-state-failed`, the bold summary, the
dim cause and fix, and what the page puts in the `detail` slot folded behind the `more`
button (it reads "Hide ..." while open), beside Copy, which copies the detail's text, each
child of a slotted element a line. `kind="waiting"` draws the amber diamond instead. The box
is neutral; only that mark takes a colour. Tell reads that fail for one cause once: one
notice, their list in its detail.

## kitStyles

`kitStyles`, exported from `/m/ui/client.js`, is a stylesheet a page adds to its own shadow
root (first in a Lit page's `static styles`, or in `adoptedStyleSheets`). It draws what no
element draws, only through the theme's tokens: `.moxi-page` (the 1200 px column),
`.moxi-header` with `.moxi-title` (24 px), `.moxi-summary` and `.moxi-header-acts`;
`.moxi-toolbar`; `.moxi-section` with `.moxi-section-head`, `.moxi-note` and
`.moxi-section-acts`, and `.moxi-box`, the box its content sits in, which clips nothing
and is the size container for its table's container queries; `.moxi-table`, `.moxi-labels`
and `.moxi-group` (a group's heading row), `.moxi-num`, `.moxi-state` and `.moxi-need`;
`.moxi-chip` (with `.moxi-count` or `.moxi-waiting`), `.moxi-button` (with `.moxi-primary`,
`.moxi-quiet` or `.moxi-small`), `.moxi-tile`, `.moxi-link` and `.moxi-visually-hidden`.
The kit page (`/m/fixture/kit` in ui's tests) draws a boxed table with every mark, an empty
section and both notices with it.

## A list with a reading pane

`<moxi-ui-frame>` holds a list (its default slot) and a pane that reads one thing beside
it (the `pane` slot). At rest the list takes the full width. `frame.show(from)` opens the
pane from any control, a row or a button alike: the list narrows to one 432 px column and
the pane takes the rest, holding to the window's top and scrolling on its own. A page that
sets the frame's `pane-width-px` (`540`) gives the pane that width and the list the rest;
in a frame narrower than twice that width the two share it evenly. At 720 px
and under the pane takes the list's place at the full width, with a back link of `‹ ` and
the frame's `back` words, under the shell's top line and the phone's reads-only line,
which stay in view; the list leaves the tab order until the pane closes. A page that draws
anything above the frame hides it on a narrow screen while the pane is open. The back link, Escape and the page's own Close call `frame.requestClose()`, which
sends `moxi-pane-close`; the page calls `preventDefault()` to keep the pane open. On
closing, the focus goes back to the control that opened it.

```js
import { listKeys, popOut, toast } from "/m/ui/client.js";

const keys = listKeys({ next, previous, read, popOut: () => popOut("atlas", `item/${name}`),
                        find: () => findField.focus(), close: () => frame.requestClose() });
keyLine.textContent = keys.line;  // "j k move, Enter read, o pop out, / find, Esc close"
```

- `listKeys(on)` takes `j`, `k`, Enter, `o`, `/` and Escape on the document, each calling
  the page's handler; a key with no handler is not taken. The keys are quiet while a field
  is typed in (Escape leaves the field), while the confirm sheet is open (Escape closes
  the sheet alone), while the shell's band of pages is open at a phone's width (Escape
  closes the band alone) and while a popover is open (Escape sends the popover's
  `moxi-popover-close` alone; one that is `hidden` is not open). Wider than a phone the
  shown band takes none of them. Call `keys.stop()` when the page leaves. On
  the phone and in the window form no key is taken.
- `popOut(module, route)` opens the route in its own window in the shell's window form,
  at `/w/<module>/<route>`: the page alone, under one line naming the page and the item
  the frame's `label` names, with `Back into the page`, which shows the route in the
  window that opened it. A reload or a link opens the same form. `inWindow()` says a page
  is in it; there the open frame is the pane alone, and `navigate` within the page and
  `setAddress` keep the form. On the phone `popOut` opens nothing.

## Toasts

`toast(text, action?)` shows a short line at the window's bottom left, each run between
backticks drawn as code, with at most one action whose words and handler the page gives:

```js
toast("Turned off `atlas`.", { label: "Undo", run: () => undo() });
```

Pressing the action runs it once and takes the toast away. Toasts stack upward to three, a
fourth sending the oldest away; each leaves six seconds after it shows, and stays while
the pointer is over it or the focus is in it. A page may raise one at any time. It gives
a handle whose `close()` takes the toast away.

## Pins

A page lets a person pin the thing a row shows by placing `<moxi-ui-pin kind key label>`
in the row: one quiet `Pin` button, `Pinned` while the thing is pinned. `Pin` shows on
hover and keyboard focus, and where the page sets `--moxi-pin-shown: 1` (on `.row:hover`,
say). It draws nothing while no installed module announces its kind with `pin_kind`,
unless it carries `own`, and nothing on the phone.

```js
import { pin, pins, unpin } from "/m/ui/client.js";

const stop = pins((list) => draw(list));   // now and at every change
const { ok, text } = await pin("work-session", id, name);
```

`pin` and `unpin` resolve with `{ok, text}`. If the result is uncertain, `text` asks you
to check the pin before trying again. A refusal gives its words in `text`. `pins` gives
the function that ends the subscription. The shell keeps the pins in its state directory
and sends them as the topic `ui.pins`.
Home's Pinned section shows the pins of every kind announced.
[docs/panels.md](https://github.com/CodeManEthan/moxi/blob/moxi-ui-v0.2.10/packages/ui/docs/panels.md) has the file, the routes and declaring a kind.

## The Markdown reader

`<moxi-ui-markdown>` reads a skill's or an agent's Markdown: set its `text`. It draws with
DOM calls only, so raw HTML in the text stays text, a link opens only a web or mail
address (in a new tab; any other target is its words alone), and an image is its alt text.
Front matter is left out. Each heading gets an id from its words. With the `show-contents`
attribute, a margin at the right lists the headings of levels 1 to 3, above what the page
puts in the `margin` slot; at 720 px and under the margin moves above the document without
the list. `reader.contents` gives those headings.

## The strip of tabs

`<moxi-ui-tabs>` is a strip of tabs: fixed ones, closable ones after them, an action after
the tabs and a slot at the right end. `/m/ui/client.js` defines it, with its tabs
`<moxi-ui-tab>`, so a page places it with attributes and bundles nothing. It draws what its
tabs carry and decides nothing: the page says which tab is selected and removes a tab it
closes.

```html
<moxi-ui-tabs label="Usage views">
  <moxi-ui-tab key="overview" selected>Overview</moxi-ui-tab>
  <moxi-ui-tab key="prices" label="Prices, one model has no price">Prices ●</moxi-ui-tab>
  <moxi-ui-tab key="s:6557229d" closable title="billing-export, Nov 26 09:12">billing-export</moxi-ui-tab>
  <button slot="action" type="button">+ Open…</button>
  <span slot="end">Claude 38% left</span>
</moxi-ui-tabs>
```

- **A tab.** Its children are its label, as text or elements. `key` is opaque and comes
  back in the events. `label`, when set, is its accessible name in place of its text.
  Each tab is edged on its top, left and right in 1 px `--moxi-border`.
  `selected` (a flag) draws it in the text colour at weight 600 with the accent bar and
  fills it with `--moxi-bg` over the strip's bottom line, so it stands open onto its view.
  `closable` (a flag) adds a close button named `Close <name>`; a closable tab
  is at most `--moxi-tab-max` (220px) wide, its label cut with an ellipsis, and shrinks to
  `--moxi-tab-min` (96px) before the strip scrolls. A gap is drawn before the first
  closable tab that follows one that isn't. A tab with `hidden` is not drawn, and a child
  that is no tab and has no slot is not drawn either.
- **The strip.** `label` is the tab list's accessible name. The `action` slot sits just
  after the tabs and the `end` slot at the right end; neither scrolls. The strip is
  `--moxi-tabs-height` (40px) tall; its bottom line in `--moxi-border` runs under every
  tab but the selected one.
- **Events.** A click on a tab, or Enter or Space on it, sends `moxi-tab-select`; a click
  on its close button, or Delete on a closable tab, sends `moxi-tab-close`. Each bubbles
  and crosses shadow roots, with `{key}` (null for a tab with none). A key held down or
  held with a modifier sends nothing.
- **Keys.** The strip is one tab stop: the selected tab, else the first, of the tabs
  drawn, so hiding or showing a tab moves it. The left and right arrows move the focus
  along the tabs drawn, wrapping at the ends, and Home and End go to the first and the
  last; moving the focus selects nothing. Once a tab closed with the
  focus in it is gone, the focus goes to the tab in its place, else the new last one.
- **Overflow.** Tabs that don't fit scroll sideways, and the edge with tabs out of sight
  fades. The strip scrolls to show the selected tab and the tab the focus moves to, and a
  wheel turned over the tabs scrolls them.

## The meter and the spark

`<moxi-ui-meter>` is a small bar: its used part, ticks across it and a label beside it.
`<moxi-ui-spark>` is a sparkline: a small line of values over time with a dot on the last.
`/m/ui/client.js` defines both, so a page places them with attributes and bundles nothing.
Each draws what its attributes carry and reads nothing, in the theme's colours only.

```html
<moxi-ui-meter value="62" tick="70" label="62% used, 70% of the week gone">62% used</moxi-ui-meter>
<moxi-ui-spark values="3120 2890 3410 4178" label="Cost by window, last four"></moxi-ui-spark>
```

| `<moxi-ui-meter>` | draws |
|---|---|
| `value` | The used part, `value` of `max`, held to the bar. Unset or not a number, the bar is empty and reports no value. |
| `max` | The bar's whole: 100 when unset, not a number or not above 0. |
| `tick` | One or more marks across the bar on the same scale, such as how much of a window's time has gone, each in `--moxi-text` edged in `--moxi-bg`: numbers separated by commas or spaces, each held to the bar, a part that is not a number left out. Unset, none is drawn. |
| `tone` | `warn`, `error` or `faint` draws the used part in `--moxi-warn`, `--moxi-error` or `--moxi-text-faint`; unset, it is `--moxi-text-dim`. The bar's ground is `--moxi-track`. |
| `label` | The bar's accessible name. Unset, the label's text names it. |
| its children | The label, after the bar: small, dim, cut with an ellipsis. |

The bar is a `meter` to assistive tech, from 0 to `max`, and `--moxi-meter-width` (72px)
by `--moxi-meter-height` (6px).

| `<moxi-ui-spark>` | draws |
|---|---|
| `values` | Numbers separated by commas or spaces, spread evenly from the left edge to the right, with a dot in `--moxi-text` on the last number. An entry that is not a number (`-`) is a gap in the line; a value alone between gaps is a small dot. One value alone sits at the right. |
| `min`, `max` | The scale's bottom and top, each the values' own when unset; a value past either is held to it. With the two the same, the line sits halfway up. |
| `label` | Its accessible name, as an image. Unset, it is hidden from assistive tech. |

The line is `--moxi-text-dim`, and the spark is `--moxi-spark-width` (70px) by
`--moxi-spark-height` (18px).

## The harness mark

`<moxi-ui-harness>` marks which harness a session runs on: a rounded square with two
letters in the harness's colour on a light tint of it. `/m/ui/client.js` defines it, so a
page places it with attributes and bundles nothing. It draws what its attributes carry and
reads nothing; ui holds no harness's display name, so the page passes it.

```html
<moxi-ui-harness name="claude" label="Claude Code" model="opus"></moxi-ui-harness>
```

| `<moxi-ui-harness>` | draws |
|---|---|
| `name` | The harness. claude draws `Cl`, codex `Cx`, grok `Gk`, muse `Mu` and antigravity `Ag`, each in its kind colour. Any other name draws two letters from the name alone, in `--moxi-text-dim`: its first letter upper case and its second lower case; if those are one of the five, the first and last letters; if those are too, the first letter and `x`. So two names can share letters, and a name shows the same letters on every page. `command` draws `>_` in `--moxi-text-dim`, and `any` a `*` in an outline. Names separated by commas (`claude,codex`) draw a mark each, side by side, as one image. Unset or blank, nothing is drawn. |
| `label` | The display name, such as the `harness_name` a module's route sends. Unset, the name stands in. |
| `model` | The model, added to the mark's name. |
| `size` | `small` (16px, a chip's), `large` (28px) or `xlarge` (36px, a card's head); unset or any other word, 20px, a row's. |

The mark is an image to assistive tech named `<label> · <model>` (`Claude Code · opus`;
without a model, the label alone), and the same words are its tooltip, so the letters are
never the only sign of the harness.

| harness | colour |
|---|---|
| claude | `--moxi-harness-claude`, else `--moxi-kind-4` |
| codex | `--moxi-harness-codex`, else `--moxi-kind-1` |
| grok | `--moxi-harness-grok`, else `--moxi-kind-2` |
| muse | `--moxi-harness-muse`, else `--moxi-kind-3` |
| antigravity | `--moxi-harness-antigravity`, else `--moxi-kind-5` |

No theme sets a `--moxi-harness-<name>` property, so each harness takes its kind colour;
a theme that sets one gives that harness its own colour. The tint is
`color-mix(in srgb, <colour> 10%, var(--moxi-bg-raised))`, and ui's contrast test holds
each kind colour and `--moxi-text-dim` at 4.5:1 on its tint in every colour set.

## The popover and the switch

`<moxi-ui-popover>` is a box of the page's own content that hangs beside a control, such as
an `Open…` button's list or a figure's working. `<moxi-ui-switch>` is a segmented switch, one
choice of a few, each `<moxi-ui-segment>` child one choice. `/m/ui/client.js` defines them,
so a page places them and bundles nothing. Each draws what it carries and decides nothing:
the page sets what shows and answers their events.

```html
<moxi-ui-popover label="Open a session">…the page's content…</moxi-ui-popover>
<moxi-ui-switch label="Chart shows" value="cost">
  <moxi-ui-segment value="cost">Cost</moxi-ui-segment>
  <moxi-ui-segment value="tokens">Tokens</moxi-ui-segment>
</moxi-ui-switch>
```

| `<moxi-ui-popover>` | does |
|---|---|
| its children | Its content. It shows while it is in the document; the page removes it to close it. |
| `label` | Its accessible name, as a `dialog`. |
| `anchor` (property) | The element it hangs from. It goes under the anchor, else over it, else beside it, centred on the anchor and kept inside the window, and goes again when its size or the window's changes or anything scrolls. With no anchor it is out of sight. |
| `line` (property) | The box it must not cover, such as the anchor's row; unset, the anchor itself. |
| `reveal()` | Scrolls the window, when the anchor is near the foot or under the top edge, so the popover opens under its line at its height now. Call it once the content is in. |
| `place()` | Places it again, as the window is now. |
| `moxi-popover-close` | Sent for Escape, or a press outside it and its anchor, with `{reason}`: `escape` or `outside`. It bubbles and crosses shadow roots. The page removes the popover, or keeps it open. |

It moves no focus; where the focus goes on close is the page's. It is
`--moxi-popover-width` (460px) wide, at most the window's width, and at most
`--moxi-popover-height` (`min(70vh, 640px)`) tall, its content scrolling past that, on
`--moxi-bg-raised` with a `--moxi-border-strong` edge. A page sets
`--moxi-popover-width` on it in its own styles for a wider one.

| `<moxi-ui-switch>` | does |
|---|---|
| `<moxi-ui-segment value>` children | The choices, in order; each one's children are its words. |
| `value` | The chosen segment's value, outlined in `--moxi-accent`, its words in `--moxi-text`; the others are dim. Unset, none is chosen. |
| `label` | Its accessible name, as a `radiogroup`; the segments are its radios. |
| `disabled` | Turns the whole switch off: no segment is a tab stop and none sends. |
| `moxi-switch-change` | Sent with `{value}` for a click on a segment other than the chosen one, or Space or Enter on it. It bubbles and crosses shadow roots. The page sets the switch's `value`. |

The switch is one tab stop, the chosen segment, else the first. The arrow keys step the
choice, wrapping at the ends, and Home and End go to the first and the last; each moves
the focus and sends `moxi-switch-change`, as a radio group's keys do. A setting with a few
choices (a `choices` control on the Settings page) is drawn as one.
The segmented switch picks one of a few; a thing that is only on or off is `<moxi-ui-toggle>`.

`<moxi-ui-toggle>` is an on/off switch, defined by `/m/ui/client.js` like the others, so a
page places it by its attributes and bundles nothing. Take it for one thing that is on or
off, and `<moxi-ui-switch>` for one choice of a few, each with its own words. It draws
what it carries and decides nothing: a press asks for the other state, and the page sets
it.

```html
<moxi-ui-toggle label="Loud" data-control="loud" on></moxi-ui-toggle>
```

| `<moxi-ui-toggle>` | does |
|---|---|
| `on` | Present, it is on: its ground and edge `--moxi-text`, its knob in `--moxi-bg` at the right. Absent, it is off: `--moxi-bg-raised` edged in `--moxi-text-dim`, its knob at the left. |
| `disabled` | It is no tab stop, carries `aria-disabled="true"`, is drawn at 0.6 opacity, and sends nothing. |
| `label` | Its accessible name, as `aria-label`. Unset or blank, it sets none, and an `aria-label` or `aria-labelledby` the page gave it stands: an `aria-label` that gave way to `label` comes back. |
| `tone="danger"` | While on, its ground and edge are `--moxi-danger`; off, it changes nothing. Any other tone draws as unset. |
| `hidden` | Hides it. |
| `moxi-toggle-change` | Sent with `{on}`, the state asked for, for a click, or Space or Enter pressed once with no modifier. It bubbles and crosses shadow roots. The page sets or takes away `on`; left as it is, the toggle stays as it is. |

The element itself is the switch: `role="switch"`, `aria-checked`, its name and its one tab
stop are on it, so a page's own attributes, such as `data-control`, stand beside the role,
and the focus stays on it through a press and through the page's change. A key held down
asks once, and Space does not scroll the page. It is 36 by 20 px, and the knob's place says
the state as well as the colour, in forced colours too. A setting that is a `bool`, and each
entry of a switch table, is drawn as one on the Settings page.

## The kind colours

A page that tells up to five kinds of item apart in one list, such as mail, hooks and
background work in one feed, colours each kind's mark or label with one of the theme's five
kind colours, `--moxi-kind-1` to `--moxi-kind-5`. They are muted colours in every colour
set, light and dark, `plain` included, told apart from each other, from the state colours
(`--moxi-state-*`) and from the text and accent colours, and each holds 4.5:1 on every
background of the theme, so a kind's label can be written in its colour. Give each kind its
own shape or word as well, so the list still reads for someone who can't tell the colours
apart. The page chooses which kind takes which colour.

## The chart colours and the sizes

A chart draws its series from `--moxi-series-1` to `--moxi-series-6`, in that order, with
`--moxi-track` for its grid lines. In every colour set they are six cool colours, blues,
violets and a pink, none of them green, amber or red, so a series never reads as a state;
each holds 3:1 on `--moxi-bg-raised`, the card a chart sits on. Draw the fifth and sixth
hatched or dashed, so no two series differ by colour alone.

The theme's sizes: `--moxi-font-size-xs` (12px, labels and chips), `--moxi-font-size-lg`
(17px, a sub-page title), `--moxi-font-size-xl` (24px, a page title) and
`--moxi-font-size-figure` (30px, a tile's figure); a spacing scale on 4 px,
`--moxi-space-1` to `--moxi-space-7` (4, 8, 12, 16, 24, 32 and 48px); `--moxi-page-width`
(1200px), `--moxi-control-height` (32px), `--moxi-row-height` (40px) and
`--moxi-strip-width` (44px, a closed side panel's strip).

## The icons

`<moxi-ui-icon name="...">` draws one small line glyph, 16 px on a 16 px grid in a 1.6 px
stroke of `currentColor`, as inline SVG: no font and no fetch. `/m/ui/client.js` defines it
and exports the set's names as `ICON_NAMES`: home, session, round, project, service, hook,
mail, cache, usage, time, settings, secret, find, add, open, elsewhere, copy, reset,
problem, about, done, remove, start, hold and pin. It also draws `chevron`, the arrow of a
disclosure, pointing down: a part of a control, which whoever places it turns.

```html
<h2><moxi-ui-icon name="usage"></moxi-ui-icon> Usage</h2>
```

Put an icon before a section heading, inside a button beside its word, or in an empty
state, never alone: it is always hidden from assistive tech, so the word beside it carries
the meaning. A name it doesn't know draws nothing and takes no room. Set
`--moxi-icon-size` to draw it larger. The kit page (`/m/fixture/kit` in ui's tests) shows
every icon beside its name.

## Times on a page

A page shows every time through `times`, from `/m/ui/client.js`, so it reads in the zone
and clock the core's settings give (`moxi config set moxi time.zone America/Chicago`,
`time.clock 12-hour`; `machine` for this computer's own), not in the browser's. The shell
writes the two on its document's root each time it serves it, as `data-time-zone` and
`data-clock`, and the gateway's document carries them too; `times` reads them at each
call. The forms are those of the core's `moxi.times`:

| call | 24-hour | 12-hour |
|---|---|---|
| `times.clock(at)` | `19:12` | `7:12 PM` |
| `times.near(at)` | `19:12` today, `Fri Nov 13 09:00` in the next six days, `Nov 4 19:12` this year, `2025-11-04 19:12` | the same with `7:12 PM` |
| `times.moment(at)` | `2026-11-08 19:12` | `2026-11-08 7:12 PM` |
| `times.day(at)` | `2026-11-08` | the same |
| `times.date(at)` | `Nov 5` this year, `2025-11-05` | the same |
| `times.timeOfDay("17:30")` | `17:30` | `5:30 PM` |

`at` is epoch seconds or ISO 8601 text with a zone (`2026-11-08T14:03:09Z`, or a space for
the `T`, with a fraction or an offset); other text, and a moment outside the years 0001 to
9999 in the zone, comes back as given, the same as `moxi.times` does. `near` takes `{now, showSeconds, sayToday, words}` and `date` takes `{now, words}`:
with `words`, a day within six days either side reads as `yesterday 21:34`, `tomorrow`,
or `Wed`. `times.parseTimeOfDay("5:30 PM")` gives `17:30` and throws `RangeError` for
text that is no time of day. `duration(lengthS)`, or `duration(null, {start, end})`, gives
a length the same in every setting: `<1m`, `14m`, `3h 05m`, `13h`, `2d 4h`, `12d`. A zone
the browser doesn't know is shown in the browser's own zone, and a document with neither
attribute (a page before sign-in) in the browser's zone and clock.

A page model takes its formatter as a parameter of the `Times` type (`import type` from
`client.d.ts`), so its Node test passes `timesFor({zone: "Asia/Kolkata", clock:
"12-hour"})` and reads the same words on any machine. When Settings saves a core `time.*`
key, the tab that saved reads `GET /m/ui/api/times` and sets the two attributes, so its
times follow at their next drawing; another tab, and the phone, follow when they next
load. The phone's offline page carries the zone and clock of the last document the
gateway's worker passed on.

## Confirmed acts in a page

An act the user should confirm a second time, such as stopping a service, is a confirmed
act: it runs at most once, and only after the user says yes on a sheet the shell draws. The page declares it in its route table with `confirmed=True` and
the status route it reports on; [docs/loopback.md](https://github.com/CodeManEthan/moxi/blob/moxi-ui-v0.2.10/packages/ui/docs/loopback.md), "Confirmed acts",
has the route's whole shape. For example:

```python
Route("/api/status", "read", "moxi_usage.pagehandlers:status",
      query={"job": Field("string")}, returns={"state": Out("string")}),
Route("/api/stop", "act", "moxi_usage.pagehandlers:stop",
      body={"name": Field("string")}, returns={},
      confirmed=True, status="/api/status"),
```

A component calls it with `confirm` from `/m/ui/client.js`, never with `api`:

```js
import { api, confirm } from "/m/ui/client.js";

const outcome = await confirm("usage", "api/stop", { name: "backup" },
                              ["Stops the backup timer until you start it again."]);
if (outcome.outcome === "accepted") {
  const job = await api("usage", outcome.status.slice(1));  // "api/status?job=..."
}
```

- `confirm(module, path, body, sheet)` shows `<moxi-ui-confirm>`: the module's page title,
  the component's `sheet` lines and the body. On Confirm it makes a new `Idempotency-Key`
  from 32 random bytes and posts the body once with it. A second click sends nothing more.
  It never retries.
- It resolves with one of:
  - `{outcome: "accepted", status}`: the module took the act; `status` is its status
    route's path and query on the module's page, such as `/api/status?job=7`;
  - `{outcome: "refused", code, text}`: the act was not done. The module refused it (any
    4xx, or its 503 when it was too busy), or the shell couldn't hand it over (a page
    server that didn't start or couldn't be reached, or one that was stopping);
  - `{outcome: "unknown", text}`: the act was sent and no answer says how it went (a 500,
    a page server that ended before answering, no answer in 30 s, or no answer from the
    shell at all). The module may have acted, so the component points the user at the
    job, not at a retry;
  - `{outcome: "cancelled"}`: the user closed the sheet and nothing was sent;
  - `{outcome: "desk", text}`: on a phone where the act can't be done, the sheet told the
    user to do it at the desk, with `text` saying why, and nothing was sent. This outcome
    came with the gateway: a component that matches the outcomes exhaustively, such as a
    `switch` TypeScript checks for `never`, needs a branch for it.
- The component shows the outcome itself; the sheet closes once the answer is in.
- A sheet line may be a marked line of a change, `{text, mark}` with `mark` `added`,
  `removed` or `same`; each run of marked lines is drawn as one block with its signs and
  the theme's add and delete tints.
- `confirmRun(sheet, run)` shows the same sheet before an act the page runs itself, such
  as a page job's start: `{title, lines, label}`, `label` being the confirming button's
  words. Confirm runs `run` once and resolves `{outcome: "done", value}`; Cancel or
  Escape resolves `{outcome: "cancelled"}` without running it; a failing `run` closes the
  sheet and rejects. On the phone it resolves `{outcome: "desk", text}`.
- `api()` on a confirmed act's path throws a `TypeError`, so a component can't skip the
  sheet. `confirm()` on any other path throws one too. The shell reads which paths are
  confirmed from the page's export.
- The shell passes `Idempotency-Key` on to the page server with the other headers it
  forwards, and nothing more.

## A page that holds changes

A page that keeps changes until a Save, as Settings does, holds the shell while it has
some, so nothing moves off it without the page's say. Both calls are in `/m/ui/client.js`:

```js
import { holdLeave, setAddress } from "/m/ui/client.js";

const release = holdLeave((go) => {
  // Ask in the page's own words; call go() to leave.
});
// ...release() once no change is left, and in disconnectedCallback.
setAddress("ui", "settings/ui/more");  // the page's own address, in place
```

- `holdLeave(ask)` gives the function that releases the hold. While held, every move off
  the page (a link in the shell, `navigate()`, Back and Forward) calls `ask(go)` and does
  nothing else; `go()` releases the hold and makes the move. The shell's own redraw on a
  modules or session event waits for the release, and a load of another document gets the
  browser's prompt, except on the phone when the session ends and the page goes to sign in.
  One page holds at a time: a second `holdLeave` replaces the first.
- `setAddress(module, route)` writes the page's own address in place of the current
  history entry, so Back leaves the page, and the shell neither draws the page again nor
  asks it. It throws a `TypeError` when `module`'s panel isn't the one shown, or the route
  leaves `/m/<module>/`.

## A line shown after a wait

A page that shows a line only once a read has been out a while (`Reading…` after 400 ms)
takes the wait from `WaitClock` in `/m/ui/client.js`:

```js
import { WaitClock } from "/m/ui/client.js";

class Page extends LitElement {
  #waited = new WaitClock(400);
  connectedCallback() { super.connectedCallback(); this.#waited.start(() => this.requestUpdate()); }
  disconnectedCallback() { super.disconnectedCallback(); this.#waited.stop(); }
  render() { /* ...the Reading… line when this.#waited.waitedMs() >= 400 */ }
}
```

`waitedMs()` is the time since `start` on the monotonic clock, and never less than the due
time once the timer `start` armed has fired, so the render it asks for always draws the
line.

## A read sent after a wait

A page that waits before it sends a read it has decided on (a list read again a while after
a topic value, a field's value read once typing stops) schedules it with `readLater` from
`/m/ui/client.js`, not `setTimeout`:

```js
import { readLater } from "/m/ui/client.js";

class Page extends LitElement {
  #cancel = () => {};
  // A topic value came: read the list again once the burst it is part of has passed.
  #later() {
    this.#cancel();
    this.#cancel = readLater(() => this.#list.refresh(), 300);
  }
  disconnectedCallback() { super.disconnectedCallback(); this.#cancel(); }
}
```

The page root's `data-reading` mark (see "Testing a module's pages") counts the read from
the moment it is scheduled until a turn after the promise `read` gives has settled, so a
press waits through the wait too. `readLater` gives the function that cancels it: before
the read has run, the read never runs and the mark lets it go; after, it does nothing.

## The gateway: the UI on your phone

The gateway is a second listener of the shell, reached from a phone through the tunnel
module's `ui/gateway` target. A phone pairs by scanning a QR code the desktop shows and
registering a passkey, then signs in with the passkey. It reaches only the routes a module
marks `gateway=True`, with marked fields redacted, and every request is in an audit log.
A text that may name a path, such as a check's name, reaches the phone with each path
that starts a word, or follows `:` or `=`, with `/` or `~` cut to its last folder name, up
to the next space; a path in another form is sent as it is
([docs/loopback.md](https://github.com/CodeManEthan/moxi/blob/moxi-ui-v0.2.10/packages/ui/docs/loopback.md)
has the rule).

To set it up, outside Moxi: a Tailscale account, Tailscale on the computer and the phone,
MagicDNS and HTTPS certificates on the tailnet, and on Linux `sudo tailscale set
--operator=$USER` once. A phone already on another VPN can't run Tailscale beside it;
Cloudflare is the other provider. Then:

```sh
moxi install ui --with gateway,tunnel
moxi ui gateway enable
```

then open Settings, pick `ui`, press `Pair a phone` in its Phone group and scan the QR
code. No domain, no key to type.

The phone's pairing, sign-in and offline pages load before it holds a session, so their
look is built into their own script. Each has a top line with `Moxi` and the page's plain
name (`Pair this phone`, `Sign in`, `Offline`), the title `<name> - Moxi`, one column at
most 400 px wide, and the accent only on the button the page is for; a problem is said in
heavy words, not in a colour, and their sheet holds no error colour. Each carries a
`theme-color` per scheme, the default theme's background; the gateway's shell document
carries the colour of the theme it is drawn in, one per scheme, or one when the mode is
forced. The pages name the computer by the first label of a tailnet name (one ending in
`.ts.net`) and by the whole host otherwise, show no text from the computer's answers, and
point to `Settings › ui › Pair a phone` for a new pairing.

The pairing page checks its link with `POST /api/pair/check` as it opens, which spends
nothing, so a link that expired, was used or holds no code says so before a name is typed;
so does a reload, since the page drops the code from its address. When the check gets no
answer, begin decides. `Continue` spends the code, and the second step makes a passkey, or
pairs without one on a browser that can't make one here; either signs in and opens Home.

The sign-in page fetches its challenge as it opens. When begin's `ended` says `removed`, it
shows `This phone was removed at the desk.` before any tap, with no button, and so it does
when finish's `reason` says it; a reload of that page offers the sign-in again, for a phone
paired anew that offered its old passkey. Any other refused passkey shows `Try again`,
which runs the prompt with a new challenge. A browser with no passkeys says so, with the
way to pair again at the desk.

The gateway's worker shows the offline page in place of a page it couldn't load. When
nothing answered it says `Can't reach the computer.`, and that the computer may be asleep
or off, or the connection to it off; when the computer answered without Moxi, `The
computer answered, but Moxi didn't.`, and that Moxi isn't running there or its phone
access is off. Both name the whole host. When the worker knows when Moxi last answered,
a row between rules says it, `Moxi last answered` on the left and `today 18:52` or
`yesterday 18:52` on the right, in the zone and clock of the last document it passed on;
with no last answer the row is left out. `Try again` loads the page again, and so does
the page every 30 seconds while it is open, as the line under the button says. The last
line says that nothing from Moxi is kept on the phone, so its pages show again when it
answers. A signed-in page that loses the computer says the reason and the last answer in
one line under its top line. The worker's copy of the page is built with the other gate
pages, with the same `theme-color` metas.

| `moxi ui gateway` | what it does |
|---|---|
| `pair` | prints a one-use pairing URL, good for 2 minutes, whether or not the shell runs |
| `devices` | lists the paired devices |
| `revoke <id>` | deletes a device; its sessions end within 2 s, and its passkey's next sign-in is answered `removed` |
| `log [--days N] [--json]` | prints the audit log, today and the N-1 days before |
| `enable` | checks the extras, the tunnel and the runtime directory, sets `gateway.enabled`, starts the shell, and adds the `ui/gateway` tunnel entry when there is none. Turning the gateway on is for the operator at their own terminal: from any other run it is refused (exit 3) |
| `disable` | clears `gateway.enabled`, ending every phone session, and offers to remove the tunnel entry |

`enable` and `disable` take the person test of `moxi.terminal.person()` once. At the
operator's own terminal, beside a tunnel that offers interface 2, they add or remove the
entry in their own process, through tunnel's `add` and `remove`: tunnel's lines show, then
one question (`Go ahead?` for the add, `Remove the tunnel entry too?` for the removal), and
a failure is said as `moxi tunnel` says it, with its exit code. When what tunnel would do
changes after the answer, the command asks nothing more: it changes nothing of it, says to
run the command again, and exits 75. A no to the removal keeps the entry. A no to the add
leaves the gateway as it was before the command: tunnel asks only once the shell holds the
gateway's port, so `enable` turns the switch and the shell off again when it turned them on
itself. Any other run, and the operator's beside an older tunnel, goes through `moxi tunnel
add ui/gateway` or `moxi tunnel remove ui/gateway` as a child command, with no question of
`disable`'s own, terminal or none, and the command exits with the child's code: what tunnel
does for a run that isn't the operator's is tunnel's. When the child refuses (exit 3), the
command then names the one for the operator to run at their own terminal.

Each verb works on files: none calls the shell, so none needs a browser session.

The device file remembers the last 20 revoked devices. A sign-in with the passkey of one
of them is refused with `{"reason": "removed"}`, whether it was revoked in Settings or by
`revoke`, before or after the shell restarted; any other refused sign-in gets a 403 with
no body. An older ui that writes the file drops that list, and a revoked phone is then
refused like an unknown one.

While the shell runs it also remembers which sessions a revoke ended, and tells the
sign-in page so before any tap: `POST /api/signin/begin` answers `"ended": "removed"` to
a request whose cookie names one of them. A session that ended another way, by its age,
a sign-out, a changed address or a new pairing under the same name, gets `"ended": null`.

A device file that is there and can't be read, for a moment while another write replaces
it or for good because its content is broken, is never taken for an empty one. The
shell keeps every phone's session through it for up to 10 seconds from the first look
that failed, and looks again every 2 s; past that every session ends, and the shell's log
says why once. Until the file can be read, a pairing and a sign-in answer 503 with
`{"reason": "unread"}` and spend nothing, and the phone's page says
`Moxi on <computer> can't read its list of phones right now.` over `Try again in a
moment.`; the desk's list of phones and `devices` and `revoke` here say the file can't be
read, and `moxi doctor` warns. A revoke in Settings still ends the device's sessions at
once.

A signed-in phone reads the name it was paired under from `GET /gw/phone`, which answers
`{"name"}` for the device of the session that asks, a 403 once that device is revoked,
and a 503 while the device file can't be read.

When a request's session is not live (never signed in, signed out, ended, or sent without
its key), the gateway's 403 carries the header `Moxi-Refused: session`. Every other 403
on the gateway comes without it: the gateway takes the header out of every answer a
module or the shell itself sends there.

On the phone the client counts the session ended only on a 403 with that mark, a push
stream refused with it, or no key in the browser; `api`, `upload` and the push stream share
the one rule, and each still ignores a refusal of a key another sign-in replaced since.
A 403 without the mark is one refused read, and the page stays. An ended session takes the
page to `/signin` with `location.replace`, past a page's `holdLeave`, since nothing held
can be sent, and leaves no old rows in view. At the desk an empty 403 shows the signed-out
notice, as before.

On the phone the shell mounts no side panel, at any width, so a tablet gets none either;
Home counts what needs you for itself there, as it does with no shell.

`gateway.enabled` turns the gateway on. While it is on, the shell starts at login on systemd
and launchd (on macOS from the next login) and is restarted after a crash; on Windows the
shell's logon task starts it at every logon either way. Changing it never restarts a running
shell. `gateway.port` (8461) is the loopback port the tunnel forwards to.

Unlike 8460, the gateway's port is held by the shell itself, not by a socket unit, so it
listens on a port another program could take while Moxi isn't running. The tunnel entry
still forwards to it then, so a program that took the port could answer the phone at the
gateway's address. The phone's acts are never mounted on this port: from the phone you
can only read, redacted. `moxi doctor ui` says the same on its `gateway` row. On macOS and
Windows the gateway also has no provider check, so any local program can reach its open
routes; those still need a pairing code or a passkey.

On a machine other people log in to, a Tailscale forward outlives your login: tailscaled
keeps forwarding after you log out, while your user units, which hold Moxi's ports, stop
with your last logout. Turn on lingering for your user (`loginctl enable-linger`), or
remove the tunnel entry before you log out.

The gateway needs moxi-tunnel 0.2 or later. `moxi install ui --with tunnel` counts the extra
installed once any tunnel is, so it leaves an older tunnel as it is; `moxi ui gateway enable` and
`moxi doctor ui` name the command that raises it.

`moxi doctor ui` shows three gateway rows: `gateway` (its address, endpoint, devices and
whether the phone's acts are mounted, or what stops it), `gateway login` (whether the shell
starts at login while the gateway is on) and `gateway audit` (the audit log's directory 0700
and its files 0600). While the `gateway` extra is not installed, as `moxi modules` lists it,
each of them that is `off` carries `needs: ui[gateway]` in `moxi doctor --json`; with the
extra, an `off` row is the switch turned off and carries none.

## The check a page makes before it writes

A page server runs in the browser shell's environment, which can differ from the user's
terminal. ui's interface 2 adds `moxi_ui.api`, which a module reaches through its `ui` extra:

```python
found = moxi.modules.load("ui", interface=2)
line = found.api.check(places)   # None, or the one line to refuse with
```

`places(env)` returns `{label: path}`, the folders and files the act reads or writes,
resolved from the mapping alone. `check` resolves them twice, from the core's record of the
user's last run in a terminal and from the page's own environment, and returns None when
they agree; otherwise the line names each difference and the variables to set, with
`where()`'s place and step for the browser shell. A page act that writes calls it first
and refuses with the line. A page part that can't load ui at interface 2 refuses its write
too, and names the step: install or update moxi-ui.

Interface 4 adds the person mark. `found.api.person()` is true only during a request the
shell proxied from a browser or phone session opened from the operator's own terminal.
`PERSON_HEADER` is the shell's `X-Moxi-Person` header, and `PERSON_ENV` is Settings'
`MOXI_UI_PERSON` child hand-off. A browser-supplied copy of the header is stripped before
the shell adds its own.

Interface 5 adds the job runner, `found.api.loopback.jobs`: one thread that runs a page's
slow acts apart from their requests, in the order they came, and a record of each for the
page's status route. The handler answers 202 at once, and a second press of the same job
runs nothing. [docs/loopback.md](https://github.com/CodeManEthan/moxi/blob/moxi-ui-v0.2.10/packages/ui/docs/loopback.md), "Jobs", has
its rules.

## Page servers

The shell starts each module's page server on the first request for its page, as
`python -P -m moxi_ui.loopback.serve <module>`, and reads every module's route table with
`python -P -m moxi_ui.loopback.export <module>...`. It knows the modules from `moxi
modules --json`, which has 10 seconds a run, and 30 for each run until one has listed the
modules: the first after a cold start can take 20 seconds on a loaded Windows machine.
Until then, a request for a module's address answers 503 with `{"error": "listing",
"module": <name>}` and `Retry-After: 2` rather than 404. Both run on loopback, ui's
page-server base: [docs/loopback.md](https://github.com/CodeManEthan/moxi/blob/moxi-ui-v0.2.10/packages/ui/docs/loopback.md) has the request check, how a page
is declared, and the runner's rules.

## Testing a module's pages

`moxi_ui.testing` is a pytest plugin, installed with moxi-ui and loaded in every pytest run
beside it. Its `ui_*` fixtures start a real shell over the installed modules
(`ui_shell`), open signed-in browser contexts (`ui_page`), and run the contract check
(`ui_component_check`) and the 360 px width check (`ui_width_check`) on a module's own
components, the clipped-text check (`ui_clip_check`) on its page, and a render test's
look at its page (`ui_render`). The browser fixtures need the `testing` extra and a browser:
`pip install 'moxi-ui[testing]'`, then `playwright install chromium`. The plugin's
docstring lists every fixture. The contract check holds every request made while the
component is placed to the component's own module (and the modules it is allowed to
place), except a fetch started by another module's script already in the page, such as
a Home row reading its own module on a timer: the check tells those apart by the call
stack that started each fetch. A fetch from an element of another module that the
component placed itself still counts.

A test shell's start waits, up to its `start_timeout`, until the shell has listed its
modules without an error, and raises `ShellError` with that error when it hasn't.

`TestShell(kept=…)`, and the `kept` key of `ui_shell_options`, writes a doctor run to ui's
`checks.json` before the shell starts, so Home's Health row and the Modules page read a run
the test chose; `leave_out` names installed modules, and as `<module>[<extra>]` extras, the
shell's snapshot leaves out, as if they weren't installed.

A signed-in page opens on the shell's document at `LANDING_PATH` (`/m/ui/blank`), which
places no module's component, so a test shell starts a module's page server only when a
test opens something of that module; a test that reads Home opens `/m/ui/` itself.

The clipped-text check reads the page at 1280, 1440, 1920 and 390 px, each with the
shell's band of pages hidden, shown, hidden again and shown again, and fails on each text
or control the layout cuts off past a clipping box or the page's edge, or under a layer
placed `absolute` that paints over it. Text beyond the visible sideways edge of a scroll
box counts as clipped. When a vertical scroll box can bring text or a control into
view, the check measures the scroll box's visible area against its ancestors.
A deliberate overlay may cover the page. The check recognises a layer placed `fixed`,
a `dialog`, a `popover` element, or a dialog, menu, listbox, tooltip, status or alert
role as an overlay. An ellipsis or line clamp that hides a quarter of its text or less
passes (`ellipsis_share`).

When you name a module, the width and clipped-text checks and `ui_render` fail if the
shell shows the desk line in place of its page. Pass `allow_desk_line=True` to check or
shoot that line on purpose.

A render test is a module's look at one of its pages over long, real-looking data, marked
`render`, that calls `ui_render(page, module=..., route=...)` once the data is seeded. In
every test run it runs the clipped-text check on that page. With `--ui-shots DIR` it shoots
the page instead, for an agent to look at: at 390, 1280, 1440 and 1920 px
(`--ui-shot-widths`), at device pixel ratio 1, 844 px high below 768 px wide, 900 below
1920 and 1080 from there, with the page's clock fixed so times draw the same in every shot
(at the second of the call, or at `clock_at=` seconds since the epoch, the time a test
whose page draws where its seeded times fall seeds them from);
with the shell's band of pages shown, hidden and shown again; top down in at most three
viewport-high tiles; and again in the dark colour scheme at 1280 px
(`--ui-shot-dark-widths`, empty for none), band shown and hidden. The kit waits for the
page to settle before each take and keeps a shot once two consecutive takes have
identical PNG bytes. The kit disables partial raster in Chromium so two takes of a still
page produce the same picture. With `fixed_text=True`, just before each take it writes
the page's text in fixed form, as `--fixed-text` does for `moxi ui shots` (below), with
pytest's temp root as the run's temp folder, so two runs of one commit give the same
pictures. It is off unless asked for: without it a page is shot as it draws, for a page
whose time or length is its content. Moxi's own render tests pass it. If four takes
produce no matching pair, the test fails
with the page, width, band and colour scheme and publishes no pictures of that page.
Shots with equal bytes are kept once. A file is named `<stem>-<width>-<band>[-dark][-t<n>].png`.
The stem comes from the page's name. The kit replaces runs of characters outside
`[A-Za-z0-9._-]` with `_`, cuts the stem to 60 characters and adds a six-digit hex hash
when either step changes the name. Beside the shots it writes the
page's record, `<stem>.json`: its shots, and what the clipped-text check found at each,
kept rather than failing the test. `--ui-shot-pages` names the pages to shoot; a render
test of another page is skipped. Shots are taken under pytest's temp root and moved into
`DIR` once the test's teardown is done, so a test fence that keeps a test's writes in its
tmp still holds.

A test presses a control through `ui_press(locator)`. While reads that decide a page's
layout are out, `client.js` marks the page root (the shell's `#moxi-panel`) with
`data-reading="<n>"`, their count: each `api` read until its answer has been drawn, each
`subscribe` until its first value (at most 5 s), each `place` until its element is placed,
and each `readLater` read from when it is scheduled until its answer has been drawn.
The press waits until the mark is gone, then clicks, so a late answer never moves a
control under the click. A page that never settles fails the press with the mark's count.
The two checks wait the same way before they place a component, so the shell's own draw of
the panel never takes it out.

The shell's pages allow no eval, so a `page.wait_for_function` predicate is a function,
`"() => window.done"`, never a bare expression, `"window.done"`. Playwright evaluates a
function's text once, in a call the policy lets through, but a bare expression on every
poll, and the policy refuses each poll after the first: the wait passes only when its
condition already holds at the first poll. ui's tests refuse a bare predicate anywhere in
this repository.

A test that checks a shown time takes `ui_times`, and runs twice: the shell's root at
`Asia/Kolkata` and `12-hour` in a browser whose own zone is `America/St_Johns` and whose
locale is `en-GB`, then the root at `24-hour` with the locale `en-US`.
`ui_times.context(shell)` sets the shell's core time settings and opens a context in the
browser's zone and locale (the test takes `ui_contexts` too), and `ui_times.check(page)`
refuses a time in the page's text that `times` didn't write under the root's clock. A time
a page formats itself then fails: in the wrong clock in one run, which `check` refuses, and
in the browser's zone in both, which the test's exact text for one drawn time refuses.
`Days(zone=ui_times.zone)` (`moxi_ui.testing.days`) cuts the days a test seeds in the same
zone.

A test of a module's phone face uses `moxi_ui.testing.phone`: `gateway_shell(home, site)`
starts a shell in gateway mode with its tunnel address written, a `PhoneBridge` reaches its
gateway at `https://gw.moxi.test/`, and `pair_page(context, shell)` pairs a browser context
through the bridge and gives its page. Without a browser, `bridge.pair(shell)` gives a
`PhoneSession` for the gateway's routes. The module's docstring has an example.

A page module whose UI is optional:

- declares an extra `ui = ["moxi-ui>=V,<W"]` and an `OPTIONAL` sentence for it;
- reaches loopback, ui's page-server base, in `page.py` and its handlers only through
  `moxi.modules.load("ui", interface=3).api.loopback`, and raises `ImportError` when the
  load fails;
- imports neither from its announcement, API, CLI or console scripts;
- gets the contract check in its suite through the plugin's fixtures, by name, and never
  imports `moxi_ui`.

## A generic shot runner

`moxi ui shots` takes the screenshots `moxi rounds render` asks for, for a project with no
shot runner of its own, and writes the set and its `index.json` as the rounds README's
"The render index" describes. It takes each shot once and gets everything it needs from
its command line. Install the `testing` extra and a browser first:

```sh
pip install "moxi-ui[testing]"
python -m playwright install chromium
```

Then copy this line into the project's config (`<key>` is the project's key), with
`site` the folder of a static site under the checkout:

```toml
[projects.<key>.render]
command = ["moxi", "ui", "shots", "--root", "{root}", "--round", "{round}",
           "--stage", "{stage}", "--head", "{tip}", "--since", "{since}",
           "--at", "{shot_at}", "--out", "{shots}", "--widths", "{widths}",
           "--dark-widths", "{dark_widths}", "--pages", "{pages}",
           "--max-pages", "{max_pages}", "--site", "site"]
paths = ["site/**"]
```

A site with a server of its own takes `--serve-url URL`, `--routes LIST` and the words
that start the server after `--` in place of `--site`:
`"--serve-url", "http://127.0.0.1:5173/", "--routes", "/,/settings", "--", "npm", "run",
"dev"`. The server's first word is looked up on `PATH` alone; a script of the project's
own takes a path relative to `--root`, such as `./serve.sh` or `./serve.cmd`. On Windows
a `.cmd` or `.bat` file runs through `cmd.exe`.

| Option | Default | What it does |
|---|---|---|
| `--site DIR` | `.` | static mode: the folder under `--root` whose files are served |
| `--serve-url URL` and `-- ARGV...` | none | served mode: the words after `--` start the project's server, which answers at `URL`, a loopback address |
| `--routes LIST` | `/` | served mode: the routes, comma-joined, that are the site's pages |
| `--serve-wait-s N` | `120` | served mode: how long the server has to answer |
| `--name NAME` | `site` | the module part of every page name |
| `--browser` | `chromium` | `chromium`, `firefox` or `webkit` |
| `--fixed-text` | off | write each time of day and length in one fixed form before each shot (below) |

**Pages.** A page is a URL path, named `<name>:<path>` with the path percent-encoded as
in a URL (`site:about.html`, `site:a%20b.html`), or `<name>` for `/`. In static mode the
pages are the tracked `.html` and `.htm` files under `--site`, and the root `index.html`
is the page `site`. A changed page file is shot whatever the cap. Any other changed file
under `--site` (a stylesheet, a script, an image), or any changed file in served mode,
calls for a sample of the other pages up to `{max_pages}`, those whose text names the
changed file first. Files outside `--site` and deleted pages call for nothing. Name pages
in `render.pages` or a stage's `render_pages` by the same names.

**Serving.** Pages are served over HTTP on the loopback, never opened from disk. Static
mode serves `--site` itself, and a folder with no `index.html` answers 404. Served mode
starts the project's server in `--root` only when nothing answers at the URL yet, and
ends it, with every process it started, when the run ends. Under `--at base` the server
starts in a fresh checkout of the base with no dependencies installed, so such a run
usually ends with exit 1; then set `projects.<key>.render.command` to one that can run
there, or ask the operator for `skip:render:B<n>`.

**Shots.** Each page is shot in a fresh headless browser context with no profile and
service workers blocked, at each width and dark width, with the clock fixed at the run's
start, and its clipped text is read at each shot. A page whose load fails is still shot
and carries `error`; one that can't be pictured at all is listed under `missing`. The
runner exits 0 whenever it wrote the index, 1 when it could take no set (no browser, a
server that never answered, git that couldn't be read), and 2 for a command line it
refuses.

**Fixed text.** A page that shows the time of day or how long something took draws other
text in each run, so two runs of one commit give other pictures. With `--fixed-text`,
just before each shot, the runner writes each well-formed time of day as `00:00 AM`
under the 12-hour clock or `00:00` under the 24-hour one, and each length with its unit
kept and zeros for its digits: `14m` reads `00m`, `3h 05m` `00h 00m`, `64.8 ms`
`0000.0 ms` and `12 minutes ago` `00 minutes ago`. A length's whole part gets at least as
many digits as the widest the Moxi packages print (four for `ms`, three for `d`, two for
`s`, `m` and `h`), and a longer one keeps all of its, so a clip the real text would show
still shows. Text that is not well formed, such as `NaN:NaN`, a raw ISO stamp or a time
with `Z` or ` UTC`, is left as it is. The text is written in the document and in each open
shadow root, once per shot: a page that draws its own text again is shot as it then is.
Use it when the pictures are compared between two runs and no time or length is the
page's content; leave it off where one is, such as opening hours or a track's length.
The test kit's `shoot_page` (`moxi_ui.testing.browser`) does the same when given
`fixed_text=FixedText(temp_dirs=...)`, and also writes each of `temp_dirs`, the folders
the run's tests write under, as one path of exactly 100 characters (`FIXED_TEMP`,
`/tmp/test-run-000...`), longer than the usual temp roots, so a path that clips still
clips; each is matched as given and resolved, with either slash. The runner has no temp folder of its own, so it writes
times and lengths only.

## Dependencies

`moxi`, Moxi's core; `starlette` and `uvicorn`, which serve every page server's requests;
`h11`, which uvicorn parses HTTP with, at 0.16 or later for its request-smuggling fix;
and `psutil`, which the shell uses to watch its page servers.

## License

MIT. See [LICENSE](https://github.com/CodeManEthan/moxi/blob/moxi-ui-v0.2.10/packages/ui/LICENSE).
