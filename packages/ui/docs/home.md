# A module on Home

Home is the shell's first page, at `/m/ui/`. `/m/ui/box/<state>/<id>` opens the same
page, for the states `resume`, `name`, `project`, `seat`, `preset`, `again`, `edit-seat`,
`edit-preset` and `edit-helper`, and so do `/m/ui/box/new/project-preset`,
`/m/ui/box/new/helper` and `/m/ui/box/new/helper/<id>`. The main piece reads which one.
An id uses a tilde and two hex digits per escaped UTF-8 byte. In a project preset address a bare
colon separates the id and the optional comms name, as in `/m/ui/box/preset/crew:ops~3A2`.
Other box addresses show "Nothing is here". Home has one main spot and, under it, a list of
rows: one line per module that has something to say right now. A module gets onto Home by
announcing a component for it; the shell names no module.

## Announcing a seat

A component table in the module's `COMPONENTS` takes a seat on Home with three fields:

```python
COMPONENTS = {
    "now": {"script": "now.js", "title": "Sessions", "doc": "What is running now",
            "contract": 1, "place": "block", "home": True,
            "home_as": "row", "order": 20},
}
```

- `home_as: "row"` is one row under the spot. `title` is the row's label and `order` its
  fixed place among the rows, lower first.
- `home_as: "main"` is a piece for the main spot. Home has one spot, and shows the main
  piece with the lowest `order` among the installed modules (ties go to the module whose
  name sorts first).
- `home_as: "facts"` draws nothing. It reports facts about things another module's row
  draws, by key; see [Facts about another module's things](#facts-about-another-modules-things).
- `home_as` `"agents"`, `"projects"`, `"tools"` or `"log"` is a component in one of the
  desk's sections; see [The desk layout](#the-desk-layout). On the phone, which has no
  sections, a `"log"` component is a row and the others are not placed.
- Without `home_as`, a block with `home: True` is shown on the Modules page, under its
  module's Components, at `/m/ui/modules/<module>/components`.

`home_as` needs `home: True` and `place: "block"`. With anything else, or with another
word, the component is refused and the Modules page says why. `order` is a whole number
from 0 to 999; a missing or wrong one reads as 500.

`about` says what kind of key facts are joined by: `session` (a session's claim,
`<harness>/<session id>`) or `harness` (a harness's name), or a list of both,
`["session", "harness"]`. A `facts` component must carry one, to say what its facts are
about. A `row` or section component may, to say it draws things of those kinds and takes
facts about them. The modules list sends it as a list, a single word as a list of one.
Another word, an empty list, a list that names a kind twice, an `about` on any other
component, or a `facts` component without one is refused, and the Modules page says why.
A refused component's entry in the modules list carries its `title` and the `home_as` it
declared, each null where it doesn't hold, so Home can say it couldn't read it.

The `order` scale for a main piece: under 100 for a piece that is the reason most people
open Moxi. A row's `order` is only its place among the rows; the shell's own Health row is
at 900, so a row with a lower number sits above it.

With no main piece installed the spot says `Nothing needs you.`, or nothing while a row
needs the user. The phone gets no spot: its Home is the rows.

## A side panel beside the column

Home's column is 680 px wide (at most 1120 px on [the desk layout](#the-desk-layout)),
centred in the window. A main piece that opens a panel at
the window's right edge can ask Home to move the column aside, so the piece and the rows
stay in view beside the panel. The piece draws the panel itself, in its own shadow root,
with `position: fixed`, and says how wide it is by dispatching an event from itself or
from anything inside it:

```js
this.dispatchEvent(new CustomEvent("moxi-home-side", {
  bubbles: true, composed: true,
  detail: { width: 400 },
}));
```

| field | what it means |
|---|---|
| `width` | The panel's width in px. `0` when the panel closes. |

What Home does with it:

- **From 1100 px of window**, the column's centre moves to the centre of the window less
  `width`: with a 400 px panel in a 1400 px window it is 500 px from the left, and the
  column ends 160 px short of the panel. Send the event again when the width changes.
- **Under 1100 px** the column stays where it is and the panel lies over the page. Home
  keeps the width, so a window that grows past 1100 px moves the column then.
- **On the desk layout** the column narrows to the room beside the panel, 32 px clear at
  each side, so nothing in it lies under the panel: with a 400 px panel it is 816 px wide in
  a 1280 px window and 1120 px from 1584 px up. It does so while the window less `width` is
  600 px or more; under that it stays where it is and the panel lies over the page.
- **`0` puts the column back.** So does the piece leaving the spot; a piece need not
  send `0` as it goes. A `detail` without a `width` that is a number above 0 reads as `0`.
- **Only the main spot is heard.** A row component's event moves nothing, and the phone
  has no spot.

Home moves the column with a margin and a width, never with a transform, so the window
stays the box
a `position: fixed` panel is placed in: `right: 0` is the window's right edge whether or
not the column has moved. Home leaves the panel's own size and place to the piece.

## The row contract

Home places a row component in a host it keeps hidden, as soon as the modules list names
it, and draws the row itself, so every row looks the same. The component says what its
line is by dispatching an event from itself whenever the line changes:

```js
this.dispatchEvent(new CustomEvent("moxi-home-row", {
  bubbles: true, composed: true,
  detail: {
    parts: [{ text: "3 running", heavy: true }, { text: " · planner goes cold at 19:22" }],
    time: "read 19:08",
    needs: 0,
    opens: true,
  },
}));
```

| field | what it means |
|---|---|
| `parts` | The fact, as pieces of text written one after the other. Home adds nothing between them, so a part brings its own ` · ` or `, `. A part with `heavy: true` is set at weight 600. |
| `time` | Optional. The dim text at the right end, such as `read 19:08`. |
| `needs` | Optional. Above 0, the row needs the user; see the scale below. Absent or 0, it does not. |
| `opens` | Optional. `true`: a click on the row opens the component in place. |
| `open` | Optional, with `opens`: the row is shown opened with no click. |
| `bare` | Optional, with `open`: Home draws no line, and the component draws its own heading. |
| `also` | Optional. `{text, href}`: one plain line, with a link, about what the component holds that is not counted, such as `125 jobs and 66 switches also wait on the Rounds page`. |
| `unread` | Optional. `true`: the component could not read what it reports from. |

What Home does with it:

- **Nothing to report.** A `detail` of `null`, or no event yet, shows no row. Report
  `null` when there is nothing worth a line; a module with nothing to say is not on Home.
- **The line.** The component's `title` in a 96 px column, the parts, then the time. It
  is one line, cut with an ellipsis. At 720 px and under the label and the time share the
  first line and the fact wraps under them.
- **Order.** Rows that need the user sit above every row that does not, the lower `needs`
  first, then by `order`. The rest keep their fixed places by `order`. No row changes
  colour; say what is wrong in words and use `heavy` for the part that matters. Home puts
  the rows in the document in the order shown, so Tab reaches a risen row first. A row
  that moves takes your component along: it is taken out of the document and put back,
  with one `disconnectedCallback` and one `connectedCallback`, and is not placed again.
  Hold up under that: keep your state and your shadow root, take up again on connect
  what you let go on disconnect, and do not report `null` on the way. A report on
  connect is fine when it is your line now, not a first line from before the move. An element inside your row that
  held the focus gets it back after the move.
- **Opening in place.** With `opens`, a click sets the attribute `open` on the component
  and shows it under the row, at the fact's column, pushing the rows below down. `Hide`
  takes the time's place and a second click closes it, removing the attribute. Draw the
  opened content in the component's own shadow root when `open` is set. The component may
  go on reporting while it is open.
- **Without `opens`**, the row is a link to the module's page.
- **Open with no click.** While a report carries both `opens` and `open`, Home keeps the
  component shown and the attribute set, the row is no toggle and there is no `Hide`. A
  later report without `open` closes it and puts it back under the click rule. The
  component decides when: `gateway()` in `client.js` tells the phone from the desk.
- **Bare.** While a report carries `bare` with `opens` and `open`, Home draws no line
  for the row: no title, parts or time. The component shows at the row's full width,
  with no indent and no rule under it, and draws its own heading and whatever it wants
  beside it, such as a press of its own. Home still orders it by `needs` and `order`, and
  a `null` report still takes it away. `bare` without `open` is read as absent.
- **Late reports.** Home listens for as long as it is open and has no cut-off, so a row
  shows from its first report however late that comes.
- **A script that does not load** shows nothing on Home. The Modules page still lists the
  component under its module's Components.

Declare `open` among the component's `attributes` (`{"open": {"type": "bool"}}`) when it
opens.

### Items and figures

A report may carry two more lists, both optional. A report that sends neither is read as
before, and today Home still draws every row from its `parts`.

```js
detail: {
  parts: [{ text: "1 session uncovered", heavy: true }],
  needs: 20,
  items: [{ key: "20261201-1614-planner", title: "planner", words: "goes cold at 05:07 PM",
            harness: "claude", harness_label: "Claude Code", model: "opus", detail: "slot 4" }],
  figures: [{ label: "Claude Code", value: 9, harness: "claude" },
            { label: "Codex weekly", value: 92, unit: "%", max: 100, tick: 61, harness: "codex" }],
}
```

| field | what it means |
|---|---|
| `items` | One per thing that needs the user. Read only while the report's `needs` is above 0, and then every one: there is no cap. |
| `figures` | The row's numbers. Home reads the first 12 good ones and no more. |

An item:

| field | what it means |
|---|---|
| `key` | What the item is about, unique in the report: a launch id, `questions`, a plan window's id. A second item with a key already taken is left out. |
| `title` | The thing, on one line: a session's name, `3 questions`, `Codex weekly`. |
| `words` | The need in words, such as `goes cold at 05:07 PM`. |
| `needs` | Optional. A number on the scale below; absent or not above 0, the item takes the report's `needs`. |
| `harness`, `harness_label`, `model` | Optional. The harness's name, its display name and the model, for the harness mark. |
| `detail` | Optional. One dim line: a slot, an excerpt the component wrote, a reset time. |
| `href` | Optional. Where the item links: a path on the shell, or an `http` or `https` address. Any other kind of address is left out. |

A figure:

| field | what it means |
|---|---|
| `label` | What is counted or measured, on one line: `running`, `Codex weekly`. |
| `value` | A number: the count, or the used part of a meter. |
| `unit` | Optional: `%`, `jobs`. |
| `max` | Optional, a number above 0. With it the figure is a meter of `value` out of `max`; without it, a count. |
| `tick` | Optional, with `max`: one mark on the meter, on the same scale, such as the part of a window's time gone. |
| `harness`, `harness_label` | Optional. The harness the figure belongs to, and its display name. |

Home leaves out an item without a `key`, a one-line `title` or `words`, and a figure
without a one-line `label` or a number for `value`, as it leaves out a part without a
text. An optional field of the wrong type reads as absent, the rest of the item or figure
is kept. Figures never take a state colour: say what is wrong in an item's words.

### The `needs` scale

| `needs` | when |
|---|---|
| 10 | someone is blocked on the user |
| 20 | something waits for the user |
| 30 | something is broken |
| 40 | something will run out |

Use the number that fits and no other; a row that reports `needs` for something that can
wait pushes down the rows that cannot.

On the desk layout each value has one place:

| `needs` | where it goes on the desk |
|---|---|
| above 0 and under 30 | counted: each item is one in the count line's number and one in its list; a report with no items is one item made from its line |
| 30 to 39 | the count line's failing words: the report's heavy parts, or its line when none is heavy |
| 40 or more | an item that names a harness goes to that harness's facts, as a note; the rest show on the module's page and on the phone only |

### On the phone

Home on the phone is the rows, a component of the desk's `log` section among them. The
shell says on every phone page, first under the top line, `This phone reads only here.`,
and Home adds what stays at the desk: `Launch and answer at the desk.`, or `Launch at the
desk.` while the phone's acts are mounted; with no launcher installed, nothing. A row's
component runs on the phone too, so every route and topic it reads must be one the
gateway serves, with paths and free text marked. Leave out an act the phone cannot reach.

## Facts about another module's things

A component reads only its own module. When another module knows something about the
things a row draws, such as which sessions are in a turn or the name typed for a session,
it says so in a facts component, and Home hands the facts to the row as data. Neither
names the other.

```python
COMPONENTS = {
    "session-facts": {"script": "session-facts.js", "title": "Turns",
                      "doc": "Which sessions are in a turn", "contract": 1,
                      "place": "block", "home": True, "home_as": "facts",
                      "about": "session", "order": 100},
}
```

Home places each installed facts component once, in a host that is never shown, on the
desk and on the phone. The component reports its facts by dispatching an event from
itself whenever they change:

```js
this.dispatchEvent(new CustomEvent("moxi-home-facts", {
  bubbles: true, composed: true,
  detail: { facts: [{ key: "claude/0190b000-0000-7000-8000-000000000001", mark: "working", words: "working" }] },
}));
```

| field | what it means |
|---|---|
| `key` | What the fact is about: a session's claim, `<harness>/<session id>`, for `about: "session"`, a harness's name for `about: "harness"`. A session's key may also be `@<name>`, the name it was started by; whoever draws the session looks up its claim first. |
| `name` | Optional. A name to show for the thing, on one line. |
| `mark` | Optional. `working` or `idle`; another word is left out. |
| `words` | Optional. The state's word. |
| `yours` | Optional. `true` when `words` say the thing waits on the person, such as `waiting on you`; any other value, or `yours` with no `words`, is left out. |
| `figures` | Optional. At most 6, each in a row figure's shape: a session's context. |
| `work` | Optional. `{text, href?}`: the one line of what the thing works on, and where it links. |
| `since` | Optional. An ISO time: when the thing's current state began. |

Each report replaces the component's last; `null`, or no event yet, is nothing to report.
A fact without a key, a second fact for a key, and a fact left with no field are left out.
A component whose route the phone can't read reports nothing there.

What Home does with them:

- **Merged by key.** Home joins every facts component's facts of one kind by key. Two that
  give one field of one key: the lower `order` wins, then the module and name that sort
  first. `yours` goes with `words`: a key takes it only from the component whose `words`
  it takes.
- **Handed as data.** Home sets the result as the `facts` property of every row component
  whose `about` is the same kind: an object by key, each value
  `{name?, mark?, words?, yours?, figures?, work?, since?, notes?}`, with no prototype. A component
  whose `about` lists both kinds gets one object with the keys of both, which never meet. It sets it once the component is
  placed, `{}` while there are no facts, and again each time the facts change; a report
  that changes nothing sets nothing.
- **A harness's figures.** For `about: "harness"`, each key also gets `figures`: after any
  a facts component gave, every figure of every row report that names that harness, in the
  rows' order; and `notes`: every item at `needs` 40 or more that names it.

The row draws a fact in its own rows with ui's own elements, `<moxi-ui-mark>` for `mark`,
and `<moxi-ui-mark state="yours">` beside the words of a fact with `yours`.
Its own state for a thing wins over a fact's `mark`; a fact's `name` wins over its own
name. With no fact for a thing it draws what it would without facts.

## The desk layout

On the desk, while an installed component declares `home_as: "tools"`, Home is the desk
layout. Without one, and always on the phone, Home is the main spot and the rows as above.
From the top, at most 1120 px wide:

- **The title and the count line**: `12 running · 6 need you · 2 jobs running, 110 waiting ·
  3 checks failing`.
  - *N running* is the sum of the `tools` components' count figures that name a harness.
  - *N need you* shows only above 0. It is a button: it opens the counted items in place,
    under the line, and a second click closes them. The list is closed when the page opens.
  - *Jobs* are the `tools` components' count figures that name no harness, as
    `value label`, leaving out those at 0.
  - *Failing words* come from a report at `needs` 30 to 39. When a row's component opens, a
    click shows it under the line and a second click hides it; else they link to its
    module's page. A section's component stands on the page already, so its words link too.
  - *couldn't read X* names each row or section component the shell refused, whose script
    did not load, or whose last report says `unread`, with a link to the Modules page. A
    component that has sent nothing is not named: no report means nothing to report.
  - With nothing at all: `Nothing running · Nothing needs you`.
- **The main spot.**
- **The sections**, in this order: `agents`, `projects`, `tools`, `log`, each component in
  it by `order`, shown at the column's full width with nothing drawn around it: it draws
  its own heading. A section with no component is left out. A section component reports
  with `moxi-home-row` as a row does. Home reads what the report says for the count line
  only.

**While the desk first fills in**, a section is shown once the main spot is placed and
every section above it has sent its first report or failed to load, so sections appear from
the top down and none pushes away a row that is already shown. A section component
therefore sends its first report when it knows what it will draw, `null` for nothing to
say, and not while its first read is out. One that never reports holds the rest back for
one second at most, from when Home placed its first section. A press on a link or a button
of Home counts though the page moved it between press and release.

The first fill ends when every section has reported or failed, or when the limit expires.
Sections announced during the first fill share that limit. After the first fill, a new
section takes its place once it has reported or failed, or one second after it was
announced. The sections already on the desk stay visible while it waits.

Rows draw no line on the desk. They are placed and kept hidden, and reach the page only
through the count line: their counted items, their failing words, and their figures and
items that name a harness.

**The list** holds exactly the items the number counts, grouped by component in `order`,
each group with its title and its count. Each item has the amber diamond, its title,
its words, its `detail` and, with an `href`, Open. A group of more than 10 shows the first
10 and `Show N more`. The list ends with each report's `also` line, apart from the groups
and never counted; with nothing counted there is no button and no list.

## The Health row

The shell's own row. It reads the doctor run the shell keeps (`GET /m/ui/api/checks`, the
topic `ui.checks`) and says `All checks pass`, how many checks warn, or how many fail; a
failing check gives it `needs: 30`. Once a run that worked is read, its report carries two
count figures, `failing` and `warnings`. It sends no items: while a check fails, its line
is what needs the user, and opening it is how to act on it. Opened, it lists only the checks that fail or warn,
each with its fix to copy, the way to the full list on the Modules page, and `Check
again`. On the phone it shows the counts and each check's module and name, and no text
of the check's own. Each path in the name that starts a word, or follows `:` or `=`, with
`/` or `~` is cut to its last folder name; a path in another form is sent as it is.
Each kept row also carries `needs`, the part an `off` row is about while it is not
installed (`projects`, `ui[gateway]`), or null; a value not in that form is kept as null.
