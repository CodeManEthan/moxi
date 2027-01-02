// <moxi-launcher-prompt>: the launcher's piece for Home's main spot: a box to say what the
// agent should do, the title of the session, the harness and model chip, the place menu,
// the chips that say what the agent may do, and the button that starts it.
//
// Home places it in its spot and expects no report from it: a main piece is shown as it
// is. The caret is in the box as soon as the piece is drawn.
//
// A button in the box, after the harness and model chip, names where the launch works: ui's
// icon for it, the place (`moxi`, `inbox/<slug>` for a new inbox folder, following the box
// as it is typed, a folder with its dim middle shortened and the whole path in its title),
// and the agent on it beside, `planner in moxi`, or an agent's name alone in its own folder.
// For a screen reader it says `Where it works: Project moxi, agent planner`. Its wrapper
// keeps the place's word (`Project`, `Topic`, `Agent`, `One-off`, `Folder`, `Scratch`). When
// the piece connects it reads `/api/places` and works out once whether projects is there
// (the page server takes a project, and its answer lists the projects rows); the button
// opens on the newest place, or, on a Home that never launched, on the one project, on
// `Agent or project` with several, else on the home folder. Its menu (`place-model.ts`)
// reads the places, the launches running now and `/api/agents` again each time it opens and
// shows one list under headings: Agents, Projects, Topics, Inbox and Neither, each cut with
// a row that shows it whole. A name several presets start has a row per preset, saying
// which, and a pick of one puts that one on. A pick of an agent puts into the box what All
// agents' Start would, and takes another agent's seat or preset off; a pick of a place keeps
// a seat on and takes a project preset off. Typing searches every group; a typed folder path
// is offered first, under Neither. The up and down arrows move, `Enter` picks and
// `Shift+Enter` opens a running agent's session. A running agent says `running` with `Open`,
// which goes where the Seat palette's `Open` goes: to this launcher's launch that holds the
// name, else to the session that holds a seat of it where comms' roster names one, and with
// neither known there is no `Open`. Tab goes on to the next control. On a narrow page the menu fills the
// screen, with its title and `Close`. A launch names the one place the button names: Scratch
// sends `scratch` and nothing else, a new inbox folder sends `inbox`, and a folder or a
// projects row sends `scratch` off. A new inbox folder's slug is the date and the box's first
// three words. An agent home a launch running now holds keeps the button a launch, with a
// line under the box, `Agent <key> running in slot 3 · Open`. A pick sets the place, and the
// place's last launch fills the comms name: where that name is a seat's (`lineSeat`), the
// box applies that seat, as the name's own address does, and the button stays on the place
// picked. The line above the box holds the preset lists, and is not drawn while none of them
// is.
//
// While it is connected the piece listens on `document` for the event projects' add form
// sends once an add succeeds (`PROJECT_ADDED_EVENT`). It reads `/api/places` again, puts
// the new project on the place button and takes off a project preset, as a pick does, and a seat
// too. The project's lead fills the comms name as a filled value, before the name
// `/api/last` gives for a key that was a project before (`leadFirst`), and over a name set
// by hand or given by the page's address, which was for the previous place; with no lead
// such a name stays. The box's text, the caret and every other row set by hand stay. A box
// open on a session to resume or on an earlier launch stays as it is, and so does one
// where projects is not there; an event whose detail can't be read is passed over.
//
// The chip reads `/api/catalog` and `/api/form`: its face is ui's mark of the harness, then
// the harness, the model and the effort the form is filled with, until one is set in its
// menu. A read of either that failed is made again when the tab is shown again and when
// the button's menu opens. The menu is three lists side by side, the harness first, each
// harness led by its mark and its name whole, wrapped when the column is too narrow; in a
// window 720 px or narrower the harness list runs the menu's width above the other two.
// `older…` opens a field for a model's full name.
// Another harness reads `/api/form` again for it and lets go of the model and the effort
// set here and of the values filled from the last launch, which are the first harness's
// own; the comms identity for the harness picked fills, unless one was set here.
//
// `Project preset` at the line's left, and `Seat preset` at its right end, each while
// `/api/presets` lists a preset of its kind, one of its kind is applied or the presets file
// has a problem of its own, name the one preset the launch starts from, `none` dim on the
// trigger whose kind is not applied. Each opens a palette of its own kind
// (opening one closes the other): a find field, `No project preset` or `No seat preset`,
// then each preset with where it puts the launch and what it sets, a preset with a problem
// at level `error` marked `needs a fix` and the presets file's own problems at the foot.
// Arrow keys move, `Enter` picks, `Shift+Enter` launches and `e` edits the active preset
// while the find field is empty (any other `e` is typed, so a search can contain e). A
// row's `Launch` picks it and launches at once with an empty box, where the button points.
// `Edit` on the active row, and `+ New` at the foot, open the side sheet. A seat a launch running now
// holds (`/api/running`, read when a palette opens and on the topic `running`) says
// `running` with `Open`, which goes where a session's name in Home's tool boxes goes for its
// newest such launch, and `Shift+Enter` opens it. A seat whose name comms says a session holds
// that no launch of the launcher holds (`/api/agent-names`, read when a palette opens, when
// a project preset is applied and on the topic `running`) says `running` and that a session
// this launcher did not start holds it, with no `Launch`. Where comms and sessions are
// installed, comms' roster (`/m/comms/api/roster`, read after each such answer) names that
// session, and its `Open` and `Shift+Enter` go to it in sessions; else it has no `Open`.
// With comms the Project palette's `Next name` column says `next <name>` on each row, and
// while a project preset is applied and the button names the name its launch takes, the
// Names line under the box names its names in order. On a narrow page a palette fills the
// screen, with its title and `Close`. A preset picked moves the line to the place it names. A
// project picked on the line takes a project preset off, while a seat picked in its palette
// stays. Once a project on the line has filled the comms name (one just picked, the one Home
// opened on, or a project address's), and that name is a seat's, the seat is applied and
// shows on the `Seat preset` trigger and the seat line; the line stays on the project.
// `No seat preset` takes it off, and that project applies none again until another place is
// picked; another project picked takes it off too. A project whose last launch bound another
// agent's name fills that name, and applies a seat only where that name is one's. The form is
// read for the applied preset, so its values are
// what the panel and the Changed line count from, and read again with no preset for the
// user's usual values: the permission rows the preset sets off those are named on a dim
// line under the box. While a seat is applied, a line under the box names it and says
// whether it runs, and where, with `Open`, or that a session this launcher did not start
// holds its name, with `Open` where comms' roster names that session.
//
// The button names the act and where it runs: `Launch in slot 2`, `Launch in a new slot`,
// `Copy command`, `Launch headless`, `Launch in the cloud`. Its caret opens the choices `/api/targets` gives. The
// choice starts at that read's default each time the piece is drawn. The listing is read
// when the piece connects, when the menu opens, on every event of the topic `launches`,
// when the tab is shown again, and before a press when the last read is over five seconds
// old.
//
// An address under Home opens the box in one state, and applies no preset unless it names
// a seat's comms name, a seat that sets none, a preset, or a project that fills a seat's
// comms name. The piece reads
// the path when it connects: `resume` is the box on that one past session, its text the
// brief a press sends (empty until it is typed, which sends no first turn), and the button
// resumes it where it ran, with no caret and nothing sent until the press; `name` fills
// the comms name and launches, or, where the name is a seat's identity (`seatOfName`),
// opens that seat with its preset and place, as a pick in the palette does, and where it is
// no seat's identity but the name of a seat that sets none (`unnamedSeatOf`), opens that
// seat and fills the comms name too, and where it is no seat's but a project of kind
// `agent` has that key, puts the line on that project beside the name; `project` puts
// the line on that project, which applies a seat as a project picked does; `seat` puts that seat preset and its place on, by the
// preset's own name, a seat that sets no identity filling its name as the comms name;
// `preset` puts that project preset and its place on, and the name after its `:`, if
// any, fills the comms name once, else the launch takes the project's next free name. A
// preset that is not there says so in a line in the box and applies nothing; presets that
// could not be read say that, and the address is followed once a later read can say,
// unless a preset or a place was picked meanwhile. The piece brings
// itself into view. A resume address reads that one session and skips the fill from the
// last launch, so the box stays the brief. A line at the top of the box names the session
// (`pastLine`). The place and Options are off, and the title and the chips are hidden.
// The press sends the session and the box's text.
//
// `again` is drawn as `resume` is: a line at the top names the earlier launch (`Run again`
// and its `pastLine`, from the past-sessions entry of its request id), and above the button
// stands what `/api/recent` says would run now, as the Run again card words it, or why it
// can't. The text box and the + are off and nothing is filled from the last launch, since
// a press sends only that answer's request (`recentBody`), as the card's Run again does;
// the lines under the box that name what a launch from the box sends are not drawn. The
// answer is read again when the button's default place changes, on the topic `launches`
// and when the tab is shown, and at the press when it is old. The press checks the drawn
// resolution through to the launch. If it changes, the box waits for another press.
// `edit-seat`, `edit-preset`, `edit-helper` and the `new` sheets open that side sheet, as
// the palettes' Edit and New do, once both the
// presets and the catalog have answered; the box beside it applies no preset, and the
// address stays when the sheet closes.
//
// A press sends the whole form to `/api/preview` and, with its ticket, to `/api/launch`,
// as the launcher's panel does, then reads the 202's status path until the launch's row
// has started or failed. The button is off from the press to the first end; every end
// leaves a line under the box and gives the button back. A launch in the user's terminal
// is never run here: its command is copied. The lines stay until the next press or an
// edit of the box.
//
// `Cloud`, under the caret after `Headless` where `/api/targets` offers it, starts a Claude
// Code session on claude.ai through `/api/cloud-start` in place of the preview and the
// launch, and `Preview` is dim. Its row is dim, with the reason, while Scratch is on the line or a brief file is
// set; a pick it no longer offers falls back to the default and comes back with them gone.
// While it is picked the chip, the Permissions and Tools chips, `Options`, `Preset` and the
// `+` are off, the title is not drawn, and the lines under
// the box that name what a launch sets (changed rows, the fill, the preset's permission
// rows, the handoff, the brief file) and `Run again` are hidden, their state held; a dim
// line says what a cloud session gets. Where `/api/targets` says `cloud_notes_offered` and a
// project or a folder is on the line, a `Notes` line above it names the notes the session
// gets, read from `/api/cloud-notes` for that place each time Cloud is picked and each time
// the place changes, only the latest read drawn: its menu lists cloud's choices in cloud's
// order, the project's own first and picked, and a row cloud says can't be picked is dim
// with cloud's reason. Notes cloud can't give reads as its reason, and a place in the notes
// repo as cloud's refusal in the problem tone, each with no menu. The button is off until the
// read for the place answers; a read that fails gives it back, and the press then sends no
// notes. A place change picks the own row again and keeps another pick only where the new
// answer lists it pickable; another choice on the caret hides the line and holds the picks.
// Nothing is kept between visits. A press sends the place, the box's text and the notes
// picks that differ from cloud's default.
// Every line cloud gives is drawn in its order, then `Open the session`, a link the user
// clicks (never opened by the page), with its address under it, or cloud's refusal. The
// box keeps its text, a value that can do harm stays turned on, and nothing is written to
// the launch log.
//
// `Preview`, the last entry of the button's menu, sends the request a press would send to
// where the button points to `/api/preview` and draws the whole answer under the box with
// the launcher's panel's renderer (`preview.ts`): refusals, the command, the environment
// stamps, the first turn, the rows not applied or left out, the warnings, and a terminal
// launch's command to copy. The children the launch records are listed in the preview, each
// one the applied preset or `[defaults]` attaches with `Leave out`, which leaves it out of
// this launch alone (`child.NAME` in `leave_out`) and previews again. An attached child the
// preview lists no settings for, as a refused preview lists none, is named under them with
// `Leave out` too, and a child left out with `Put back`. Applying another preset puts every child back. While
// the answer holds a ticket and the request is still the one previewed it ends in
// `Launch`, which launches with that ticket and leaves the lines a press leaves; once the
// request changes, a line says so in its place. A press, another preview or a launch takes
// the preview away.
//
// A brief the applied preset or `[defaults]` writes inline, which `/api/form` withholds, is
// named on a dim line under the box, `Seat planner's brief is not sent`, with `Send it too`.
// Chosen, a launch with an empty box sends that brief, and the line says the box's text or
// a brief file goes in its place when one is there; `Don't send it` takes the choice back.
// The choice holds while the same preset is applied; applying another preset clears it.
//
// The side sheet is that same panel's frame and form renderer, opened for one preset, or
// for a new one of either kind. A Preset group comes first: Name, Project where this
// install shows it or the preset sets it, and, where projects is installed, a project
// preset's agent names as a line with no field: the project's lead and associated agents
// and the pattern's next name, each marked running, taken or next, then `…`, as
// `/api/agent-names` gives them for the preset as the sheet has it, saved or not, read
// again as the sheet opens and whenever its Project or Name changes. The line reads
// `from the project` when the names come from a project projects knows. It is absent
// where that read has no sequence for the preset (no comms, or a preset that sets
// `identity`), and on a new preset until it has a name or a project. Home for a seat,
// and Identity for a seat where it is shown or already set, sit in that group too. A new preset then offers Start from,
// which copies another preset of the same kind, or the user's defaults with no rows set.
// Once the form is in, At its start sits under that group, for a seat or a project, saved
// or new. It shows what each package adds, a switch where one is possible, and a total
// that follows the switches and the tool the sheet is set to. The person's own instruction
// files are a line outside that total. The part takes the place of the Start texts left
// out row, which this sheet leaves out of its groups and their summaries. The find field
// matches that row's label, name and doc and shows the part once, in the row's place.
// The line under the part says where the list came from, and Clear drops it, a name with
// no row among it too. The part is off while a save or a removal is out, and its event
// stops here. A sheet opened by address has it too. The panel is narrow, so the part
// uses its narrow layout, and the sheet scrolls as one piece. An attachment added or
// taken out here is not in the count. The child sheet and the Options panel keep the
// plain row. Then every catalog row of the harness, in the catalog's groups, including
// the rows the Options panel leaves out. Each row says where its value came from, and a
// row the preset sets offers Clear. A new preset's own rows read "set in this preset"
// until it is saved. Save preset and Create preset write through `/api/preset`. A refusal sits
// under the row it names; a name already taken sits under Name. A table that changed on
// disk since the sheet opened is answered with Reopen, which reads the preset again.
// Opening the sheet closes Options, and opening Options closes the sheet. The sheet
// tells Home the same width the Options panel does. On a narrow page the sheet fills
// the screen.
//
// While its harness (the one set in the sheet, else the preset's own) offers child forms
// (the catalog sends a child block and the harness is not one only the person may start),
// a seat or project sheet ends in a Children group:
// the children `[defaults]` attaches, marked as such, then the preset's own, each with where
// it comes from and `--leave-out child.NAME`, the command line's way to leave it out of one
// launch. A local row has Overrides, which opens its override rows (the child's keys less
// `from`, the report's, and the catalog rows its start mode takes), and Detach; a
// `[defaults]` row has Override here. Attach child picks any other child. A child that
// reports to its parent through comms gets a callout, the seat's Identity row drawn again
// (the same value), and `launch will refuse` while the seat has none, or `identity set`.
// The preset's rows and its attachments are saved in one write. A save's problems that no
// row draws, a child's among them, sit at the top of the group in the page server's words.
//
// `Child presets` at the line's right end, while `/api/presets` lists a child and the
// harness offers child forms, opens a palette of every child preset, shipped and the
// user's: where it comes from, the shipped child a user table replaces, its `from` and
// how many tables attach it, with `Edit` on the user's own, `Copy` (a new name) and `Edit`
// (the user's table under the shipped name) on a shipped one, and `+ New child preset`.
// Each opens the side sheet on the child's form, generated by the catalog for the harness
// a launch with no preset takes: Name, then the child's keys, the report's and the catalog
// rows its start mode takes, each saying where its value comes from (the table, its base,
// or the default), with Clear where the table sets it. An enum row is a pick whose values
// this launcher can't run yet are marked `not yet` and can't be picked; a hand-edited one
// is shown, with the problem, and Save stays off. Save and Remove write through
// `/api/child-preset` and `/api/child-preset-remove`; a refusal sits at the top of the
// sheet, `preset-changed` with Reopen.
//
// `Options`, beside the chip, opens a panel at the window's right edge, drawn here and
// fixed to the window, with the box and the button still in use beside it. The piece tells
// Home the panel's width with `moxi-home-side` when it opens and 0 when it closes or the
// piece leaves, and Home moves its column aside where the window has the room. The panel
// starts with what is wrong in the presets file as a whole, in the file's own words with its
// hint, then the card of the agent the box has on (agent-card.ts: its model, permissions,
// tools and skills, with Edit, Use no preset and its helpers) and the filled values. A pick
// of an agent in the place button's menu opens it where the shell leaves room beside Home's
// column, the caret staying in the box, and the word then names the
// agent; closed after a pick it stays closed until another agent is picked. With a preset
// applied or a fault in the file the word stands even with no rows to draw (the form or the
// catalog can't be read), and the panel holds the fault and the card alone. Then it
// holds a find field and the launch form's other rows in the catalog's groups, each group
// and subgroup opening in place and saying, while closed, which of its values differ from
// the shipped defaults. Each row is drawn by the shell's form renderer; a value changed
// there is one more row this piece sets, and goes in the launch request with the rest.
// The panel draws a row of the harness's only where the place the button launches in
// passes its flag, by the command mode `/api/form` names for that place under the comms
// name the form holds; the form is read again when that name changes. When the button
// is set to another place, a value set on a row the panel no longer draws is let go of.
//
// Tools > Built-in draws the set of built-in tools as its plain list row, then a line for
// each tool the page names with `allow` and `deny`, the one the rules hold boxed. A press
// changes that tool's own entry in the allowed or the denied tools, and the boxed word takes
// it out. A tool's scoped rules are counted on its line and open to a list with `Remove`;
// every other entry of the two rows is listed under `Other rules`.
//
// A row changed in the panel is named by its label on a dim line under the box, `Changed`,
// and counted on the word, `Options · 2`; `Reset` on that line puts every changed row back
// to what the form is filled with and leaves the box, the place, the chip and the button
// as they are. A value that can do harm is in the warning colour wherever it is drawn: the
// row's name and control, the summaries above it, and first on the line under the box.
// Picked in a row's control it is not set until `Turn on` under it is pressed, and it holds
// for one launch: once a launch with it starts, or its command is copied, the row is back
// at the form's fill, and a pick of it asks again. A launch that fails or is refused keeps
// it. A launch whose permission rows are not all at the user's usual values says so in its
// request, and each such row is one of those the lines under and above the box name.
//
// The piece reads `/api/last` when it connects and whenever what the line above the box
// names changes (a place picked, a seat applied or taken off), never on a launch, so
// nothing fills under the user's hands; an answer for a key the line no longer names fills
// nothing. The values that launch gave fill the rows the form leaves at their shipped
// defaults, the harness first. Options lists them in its `From last launch` block, under the
// agent's card or on top with none (`Default` for a default identity), each with `Clear`,
// and under its row; the Options word counts them (`Options · 3 from last launch`), in the
// warning colour, and said for a screen reader, when one can do harm. `Clear` on the last
// takes the block away and leaves Options open. A filled value is not a change; one the
// user edits becomes one, and leaves the block. A filled value that can do
// harm asks nothing and stays after a launch. A filled comms identity comms refuses a
// launch under (held, reserved, retired) shows comms' refusal beside it, in the list and
// under its row, and so does the note when a live session holds the same name in a project
// scope. The button is off until the fill is read and made, and the request names
// each filled row.
//
// `Run again` under the box lists the recent launches of what the line names, read when the
// piece connects, when what the line names changes, and on every event of the topic
// `launches`. Pointing at one, or giving it the focus, underlines it and reads `/api/recent`
// with the button's default, and a card under it says what a click runs and where, a value
// that can do harm in the warning colour, and what the click does. A click previews and
// launches that request as the button does, with the lines under the box, or copies its
// command where the default is the user's terminal; it uses the card's answer while it is
// under five seconds old and the default is the same, else reads it again, and does nothing
// for a launch that can't run again. It leaves the box, the panel and the fill as they are.
//
// The title, the first line in the box (`title.ts`), shows the name a press now gives: the
// one `/api/name` renders for the seat, the place, the model and the comms name the piece
// holds, read once the form is read and again whenever one of them changes, only the latest
// answer kept; while its template holds a date or a time, again once a minute while the page
// is shown, and when it is shown again. It is not drawn while the box is on a past session or
// Cloud is picked, since neither sends a name. Its button opens a popup under it: `This
// launch`, a field for a name typed for this launch alone, then the template's editor. Escape
// closes it and gives the focus back to the title. A typed name is a changed row, shown on the
// title with `for this launch`; once a launch with it starts, or its command is copied, it is
// let go of unless it was changed since the press, and a launch that fails or is refused keeps it.
//
// Seat > Name & notes > Session name in the panel shows the same name, with a dim sentence
// naming its template. A name typed over it is the same changed row; `Use the template` lets go
// of it. Its caret opens the same editor, drawn once: in the title's popup while that is open,
// else here. Each edit is rendered unsaved by `/api/name`; `Save template` writes through the
// shell's own settings route, never the launcher's, so a key the shell was started with locked is
// refused in the shell's words, and the name is read again after a save.
//
// After the harness and model chip, `Permissions` says in a phrase whether the agent asks
// before it acts (`Asks first`, `Edits without asking`, `Doesn't ask`), and `Tools` which
// tools it may use (`All tools`, `Read-only`, `6 tools`, `Some tools`); their words come
// from `perm-words-model.ts`, read from the rows the launch takes in the place the button
// points to. Permissions counts every other permission row off its shipped value
// (`Asks first, 2 more`) and is in the warning colour when any of them can do harm. Its menu
// lists each main row's choices, the one in force ticked and a row the place fixes shown but
// not pickable, then the counted rows and `All of them in Options`, which opens the panel at
// Access. A pick there is a changed row as one in the panel is, and a value that can do harm
// asks with `Turn on` inside the menu. Tools offers `All tools`, `Read-only` and `A list…`,
// which opens the panel at Access > Tool limit. It is drawn only on a harness that can run a
// limit and only where the form has the limit row (turns installed). A limit composes the
// permission rows itself, so picking one lets go of those set here or filled from the last
// launch, and says so in the menu; while one is on, Permissions is not drawn on Claude Code.
// A harness with no permission row in the place has no Permissions chip. When the row can't
// hold every control on one line, by measure, so a side panel that narrows the box counts,
// the Tools chip leaves it first; what it says stays in Options. At 720 px and under
// nothing leaves: the row wraps.
//
// A dim `+` at the left of the chip opens a menu drawn like the chip's. `Brief from a file`
// opens a field for a path: while one is set the box is off, a dim line under the box names
// the file with `Clear`, and the launch's first turn is that file, not the box's text. A
// launch that starts with it lets go of it, as it empties the box. `Handoff from a file`,
// where the form has the row, opens a field for a handoff's path. The handoff the launch
// sends, whether set there or filled by the user's defaults or the applied preset, is named
// on a dim line under the box, home written `~`, with `Clear`, which sends none with the next
// launch from the box; once that launch starts or its command is copied, or a preset is
// picked or applied, the preset's or the defaults' handoff shows again and is sent. The box
// stays on, since a launch's first turn may hold a brief and a handoff. A launch that starts
// with a handoff set there lets go of it, so the form's own shows again; a copied command
// and a preset leave it set, as they leave a brief file. `Continue the last session` is
// offered when the menu's read of `/api/sessions`, made each time it opens, holds a session
// of the line's place the user made and can resume now; its dim line says whether it resumes
// in a slot or copies the resume command. A click resumes it at once through `/api/resume`,
// with the lines under the box a launch has, in a resume's words. The box's text goes as the
// resume's brief, or the brief file in its place while one is set, and a resume that starts
// empties the box and lets go of the file as a launch does; an empty box sends none, and
// the session resumes with no first turn, a `go` session too. With Scratch on the line the entry is drawn dim, not clickable, and says there is none to
// continue.
//
// A launch the launch log accepts, from the box or from the shown preview, is told to the
// page with the window event `moxi-launcher-launched`, `{request_id}`, which Home's tool
// boxes mark `New` by; a copied command, a cloud start and a resume send none.
//
// In a window wider than 720px the where line stands 10px above the box, outside its
// height, and the box keeps a top margin for it.
//
// Every menu opens inside the page: after a render while one is open, and on a resize, the
// piece measures it, and shifts it left by what it passes 16 px from the page's right edge,
// or right to 16 px from the left one. A menu too wide for both keeps its left edge at
// 16 px. On a narrow page the plus, the chips and the options word wrap onto more lines.

import {
  // keep-sorted start
  LitElement,
  css,
  html,
  nothing,
  // keep-sorted end
} from "lit";
import type { TemplateResult } from "lit";
import {
  // keep-sorted start
  api,
  installed,
  navigate,
  setAddress,
  subscribe,
  times,
  // keep-sorted end
} from "/m/ui/client.js";
import {
  // keep-sorted start
  NOTHING_TO_RESUME,
  PAST_LABEL,
  agentPlace,
  boxAddress,
  boxRoute,
  isSheetAddress,
  launchRead,
  missingWords,
  pastLine,
  pastRan,
  presetsWhy,
  resumePlace,
  resumeWords,
  sessionRead,
  sheetOf,
  unreadWords,
  // keep-sorted end
} from "./address-model.ts";
import type { BoxAddress } from "./address-model.ts";
import type {
  // keep-sorted start
  ApiResult,
  FieldDescriptor,
  FormChange,
  FormValue,
  // keep-sorted end
} from "/m/ui/client.js";

import {
  // keep-sorted start
  ACCOUNT_ROW,
  ALLOWED,
  CHANGED,
  DEFAULTS,
  DENIED,
  HIDDEN_FLAG,
  NOT_IN_SET,
  NOT_YET,
  NO_MATCH,
  OTHER_RULES,
  PANEL_GROUPS,
  PANEL_WIDTH_PX,
  RESET,
  SIDE_EVENT,
  accountChoices,
  afterLaunch,
  asksFirst,
  changedValue,
  changes,
  childChoices,
  childFieldsFor,
  childOffered,
  drawnField,
  findRows,
  isDanger,
  isToolsView,
  keptOptions,
  modeOf,
  offRows,
  optionsLabel,
  optionsWord,
  otherRules,
  panelFields,
  panelGroups,
  parseSignins,
  pickAccount,
  pressTool,
  rowLabel,
  rulesWord,
  toolLines,
  toolLists,
  turnedOn,
  valueNow,
  withOption,
  withTools,
  withoutRule,
  // keep-sorted end
} from "./options-model.ts";
import type {
  // keep-sorted start
  AccountChoice,
  Change,
  Mode,
  PanelField,
  PanelGroup,
  PanelRow,
  PanelSub,
  Pending,
  ToolLine,
  ToolLists,
  ToolRule,
  ToolWord,
  Word,
  // keep-sorted end
} from "./options-model.ts";

import {
  // keep-sorted start
  BY_DEFAULT,
  CLEAR,
  FROM_LAST,
  HARNESS_ROW,
  IDENTITY_ROWS,
  PROJECT_ADDED_EVENT,
  addedProject,
  childLeaveOutFlag,
  fillIn,
  fillNote,
  fillOf,
  fillRows,
  filledAt,
  filledNote,
  filledRefusal,
  fills,
  fromLast,
  harnessStep,
  keptFill,
  keptForPick,
  lastFor,
  lastKey,
  lastWhen,
  leadFirst,
  leftChildren,
  parseLast,
  pickedHarnessFill,
  presetChildren,
  refusalNote,
  toggleLeftOut,
  withChildLeaveOuts,
  withoutFill,
  // keep-sorted end
} from "./fill-model.ts";
import type {
  // keep-sorted start
  AddedProject,
  FillRow,
  Last,
  LastKey,
  // keep-sorted end
} from "./fill-model.ts";
import {
  // keep-sorted start
  FOLLOW_FOR_MS,
  FOLLOW_MS,
  NO_PRESET,
  choiceKey,
  fieldsFor,
  filledFields,
  fixedConflict,
  fixedField,
  fixedFormValue,
  fixedOf,
  followedOf,
  formPath,
  launchBodyForPreview,
  outcomeOf,
  parseCatalog,
  parseForm,
  parsePasts,
  parsePresets,
  parsePreview,
  same,
  shownValue,
  // keep-sorted end
} from "./panel.ts";
import type {
  // keep-sorted start
  Catalog,
  ChildAttachment,
  ChildFields,
  ChildSummary,
  Choice,
  Form,
  LaunchBody,
  Past,
  Preset,
  PresetProblem,
  PresetValue,
  Preview,
  PreviewChild,
  // keep-sorted end
} from "./panel.ts";
import {
  // keep-sorted start
  CLOSE,
  HELD_OUTSIDE,
  NAMES,
  NEEDS_FIX,
  NEXT,
  NO_HELD_PLACES,
  OPEN,
  PALETTES,
  RUNNING,
  SEAT,
  afterPick,
  fileProblems,
  found,
  lastQuery,
  lineSeat,
  moved,
  nameWords,
  namesLine,
  namesShown,
  paletteCount,
  paletteHeads,
  paletteRows,
  paletteSub,
  parseHeldPlaces,
  presetFace,
  presetOff,
  presetPlace,
  rowAct,
  sameChoice,
  seatIdentity,
  seatLine,
  seatOfName,
  seatRun,
  unnamedSeatOf,
  // keep-sorted end
} from "./preset-model.ts";
import type {
  // keep-sorted start
  HeldPlaces,
  Kind,
  PaletteRow,
  // keep-sorted end
} from "./preset-model.ts";
import {
  // keep-sorted start
  hrefOf,
  openPlace,
  parseRunning,
  // keep-sorted end
} from "./running-model.ts";
import type {
  // keep-sorted start
  Place as SessionPlace,
  RunningEntry,
  // keep-sorted end
} from "./running-model.ts";
import {
  // keep-sorted start
  CLOUD_NOTE,
  CLOUD_NOTES_NOTE,
  CLOUD_PRESSED,
  IDLE,
  LAUNCHES_LIST,
  NOTES_DEFAULT,
  NOTES_READING,
  NOTES_UNREAD,
  NOTES_WORD,
  NO_PLACE,
  OPEN_SESSION,
  PRESSED,
  RESUMING,
  SLOTS_UNREAD,
  STARTING,
  TARGETS_FRESH_MS,
  acpOffered,
  afterNoAnswer,
  aroundLaunches,
  buttonWords,
  chipFace,
  chipMenu,
  cloudDim,
  cloudRequest,
  cloudStarted,
  copied,
  dangerSentences,
  edited,
  followed,
  following,
  formUnread,
  handoffAtCopy,
  handoffAtLaunch,
  handoffAtPreset,
  handoffOf,
  harnessName,
  hasEffort,
  inFlight,
  launchRequest,
  launched,
  nextAgentName,
  notLaunched,
  notesFace,
  notesKept,
  notesMenu,
  notesMoved,
  notesOf,
  notesQuery,
  notesSent,
  notesToggled,
  openWhere,
  parseAgentNames,
  parseNotesChoices,
  parsePlaces,
  parseTargets,
  pickValues,
  placeButton,
  placeTime,
  placed,
  previewed,
  relabelOf,
  resumeSent,
  runMenu,
  runOf,
  stopped,
  takesInbox,
  takesScratch,
  tilde,
  typedFolder,
  valueOf,
  whereFace,
  // keep-sorted end
} from "./prompt-model.ts";
import { agentCard } from "./agent-card-model.ts";
import type { AgentCard, CardHelper, CardRow } from "./agent-card-model.ts";
import { CARD_STYLES, cardView } from "./agent-card.ts";
import { go } from "./go.ts";
import {
  // keep-sorted start
  ALL_IN_OPTIONS,
  ALL_TOOLS,
  A_LIST,
  LIMIT,
  LIMIT_LIST,
  PERMISSIONS,
  READ_ONLY,
  TOOLS,
  limitTakesPermissions,
  permWords,
  toolsWords,
  // keep-sorted end
} from "./perm-words-model.ts";
import type { PermList, PermWords, ToolsWords } from "./perm-words-model.ts";
import { addressOf as launchAddress } from "./launch-address.ts";
import {
  // keep-sorted start
  ANOTHER_FOLDER,
  FIND_ONE,
  GROUP_WORDS,
  MENU_TITLE,
  OLDER_AGENTS,
  TYPE_PATH,
  inboxSlug,
  moreWords,
  oneGroups,
  oneMiss,
  oneOrder,
  oneRows,
  placeLine,
  slugDate,
  // keep-sorted end
} from "./place-model.ts";
import type {
  // keep-sorted start
  AgentOn,
  AgentPick,
  Group,
  GroupView,
  OneFacts,
  OneRow,
  // keep-sorted end
} from "./place-model.ts";
import { parseAgents } from "./agents-model.ts";
import type { Agents } from "./agents-model.ts";
import { ALL_ADDRESS } from "./agents-address.ts";
import {
  // keep-sorted start
  BRIEF_FILE_FIELD,
  BRIEF_FROM_FILE,
  CLEAR_FILE,
  CONTINUE_LAST,
  HANDOFF_FILE_FIELD,
  HANDOFF_FROM_FILE,
  PLUS_LABEL,
  SESSIONS_READ,
  continueWords,
  lastSession,
  noneToContinue,
  noneWords,
  resumeBody,
  takesBriefFile,
  takesHandoff,
  // keep-sorted end
} from "./plus-model.ts";
import type {
  // keep-sorted start
  AgentNames,
  ChipItem,
  Flight,
  Known,
  LaunchRun,
  Line,
  NameRelabel,
  NotesChoices,
  NotesPicks,
  NotesSent,
  Pick,
  Place,
  Places,
  Run,
  RunRow,
  Targets,
  // keep-sorted end
} from "./prompt-model.ts";
import {
  // keep-sorted start
  CARD_FRESH_MS,
  OFF_DEFAULTS,
  OWN_DEFAULTS,
  RUN_AGAIN,
  againRun,
  againWords,
  cardAct,
  leftOutWords,
  parseRecent,
  parseRecents,
  placeWords,
  postureWords,
  presetWords,
  ranWhere,
  recentBody,
  recentQuery,
  runsWith,
  sameAnswer,
  sameDefault,
  // keep-sorted end
} from "./recent-model.ts";
import type {
  // keep-sorted start
  Ran,
  Recent,
  RecentAnswer,
  RecentRequest,
  Shows,
  // keep-sorted end
} from "./recent-model.ts";
import {
  // keep-sorted start
  ADD,
  CANCEL,
  DATE_FORMATS,
  DATE_WORD,
  EVERY_PROJECT,
  KEEP_FOR,
  NAME_ROW,
  PIECES_WORD,
  SAVE,
  TYPED,
  USE_TEMPLATE,
  WRITTEN,
  addList,
  dateFormat,
  dateSample,
  draftOf,
  followsClock,
  keepShown,
  nameNote,
  nameQuery,
  parseName,
  saveBody,
  saveSaid,
  titleFace,
  tokens,
  typedName,
  withDate,
  withPiece,
  withoutPiece,
  // keep-sorted end
} from "./name-model.ts";
import type {
  // keep-sorted start
  Draft,
  NameContext,
  Named,
  Piece,
  // keep-sorted end
} from "./name-model.ts";
import {
  // keep-sorted start
  TITLE_STYLES,
  titleLine,
  // keep-sorted end
} from "./title.ts";
import {
  // keep-sorted start
  PREVIEW_STYLES,
  copyView,
  previewView,
  // keep-sorted end
} from "./preview.ts";
import {
  // keep-sorted start
  PREVIEWING,
  PREVIEW_STALE,
  inlineBrief,
  previewEntry,
  sendForAt,
  sentRows,
  // keep-sorted end
} from "./preview-model.ts";
import type { InlineBrief } from "./preview-model.ts";
import {
  // keep-sorted start
  ATTACH,
  CHANGED_CODE,
  CHILDREN_GROUP,
  CHILD_PALETTE,
  COPY,
  CREATE_CHILD,
  CREATE_PRESET,
  DETACH,
  EDIT,
  FROM_PROJECT,
  INHERITED,
  INLINE_KEPT,
  LAUNCH_REFUSES,
  MORE_NAMES,
  NAMES_LABEL,
  NEEDS_IDENTITY,
  NEW_CHILD,
  OVERRIDE,
  OVERRIDES,
  OVERRIDES_INHERITED,
  REMOVE,
  REMOVE_ASK,
  REMOVE_CHILD_ASK,
  REOPEN,
  REPLACE,
  SAVE_CHILD,
  SAVE_PRESET,
  SET_HERE,
  SHADOWS,
  START_FROM,
  START_TEXT_OFF,
  YOUR_DEFAULTS,
  adoptForms,
  applyAnswer,
  applyChildAnswer,
  askRemove,
  attachChild,
  attachChoices,
  attachmentFields,
  attachmentProblems,
  attachmentRows,
  bannerText,
  canSave,
  canSaveChild,
  childCreating,
  childLines,
  childProblemLines,
  childRemove,
  childSave,
  childSub,
  childTitle,
  clearAttachment,
  clearChild,
  clearRow,
  detachChild,
  editAttachment,
  editChild,
  editChildName,
  editField,
  editName,
  editsOnKey,
  identityLine,
  identityNote,
  nameMark,
  namesPath,
  openChild,
  openNew,
  openNewChild,
  openSheet,
  overlayOwn,
  parseSaved,
  parseSheetNames,
  pickAttachment,
  pickChild,
  presentFields,
  presetRemove,
  presetSave,
  problemText,
  reopenSheet,
  replaceRow,
  setQuery,
  setStart,
  sheetBlocks,
  sheetCount,
  sheetHarness,
  sheetMatches,
  sheetNames,
  sheetSource,
  sheetSub,
  sheetTitle,
  sourceLine,
  startOff,
  takeStartOff,
  toggleAttachment,
  toggleOpen,
  // keep-sorted end
} from "./sheet-model.ts";
import type {
  // keep-sorted start
  AttachmentRow,
  ChildLine,
  ChildSheet,
  Saved,
  Sheet,
  SheetBlock,
  SheetLine,
  SheetNames,
  SheetSub,
  // keep-sorted end
} from "./sheet-model.ts";
import type { StartTextOffChange } from "./start-cost.ts";
import "./start-cost.ts";

const TAG = "moxi-launcher-prompt";
/** The page widths Home needs left beside Options for its regular and desk columns. */
const CLEAR_PX = 700;
const DESK_CLEAR_PX = 600;
/** Auto-opening starts at this window width, including when the desk column could fit sooner. */
const OPENS_BESIDE_PX = PANEL_WIDTH_PX + CLEAR_PX;
/** A child's act in the preview, the line under it once one is left out, and its undo. */
const LEAVE_OUT = "Leave out";
const LEFT_OUT_HERE = "left out of this launch, as";
const PUT_BACK = "Put back";
/** Beside a child the preset attaches that a refused preview lists no settings for. */
const NOT_LISTED = "attached; to leave it out of this launch, as";
/** The child palette's line under its title, and Attach child's unpicked choice. */
const CHILD_PALETTE_SUB = "children a seat or project can start; open one to change it";
const PICK_CHILD = "choose a child preset";
const NAME_WORD = "Preset name";
/** What the child sheet says where the harness offers no child form. */
const NO_CHILD_FORM = "The harness a launch takes with no preset offers no child presets.";
/** Beside a value this launcher can't run yet. */
const NOT_YET_SAVE = "so the sheet can't save it; pick another value";
/** The id of the card under a recent, which names the recent it is for. */
const CARD_ID = "recent-card";
/** The optional modules whose places the line's menu lists, each while the shell lists it
 * and `/api/places` answers for it. */
const PROJECTS = "projects";
const NOTES = "notes";

/** `/api/recent`'s answer for one recent, read with the button's default `run`, at `at` by the
 * page's clock. */
interface Card {
  id: string;
  answer: RecentAnswer;
  run: LaunchRun;
  at: number;
}
/** The least room an open menu leaves between itself and each edge of the page. */
const MENU_EDGE_PX = 16;
/** The place menu's width at most, where the box is wider. */
const PLACE_MENU_PX = 600;

/** Where the box's row wraps rather than lets the Tools chip go. */
const NARROW_QUERY = "(max-width: 720px)";

/** The least room between the box's controls and its launch button. */
const ROW_GAP_PX = 12;
/** How often the title's name is read again while its template follows the clock. */
const CLOCK_MS = 60_000;

const STYLES = css`
  :host { display: block; position: relative; min-width: 0; color: var(--moxi-text); font-family: var(--moxi-font-sans); }
  * { box-sizing: border-box; }
  button { margin: 0; cursor: pointer; }
  .above { position: absolute; left: 0; bottom: calc(100% + 10px); max-width: 100%; padding: 0 2px;
           color: var(--moxi-text-dim); font-size: 14px; line-height: 20px; white-space: nowrap; }
  .above .k { margin-right: 10px; }
  .anchor { position: relative; display: inline-block; }
  .above .anchor { position: static; }
  .where { display: inline-flex; min-width: 0; max-width: 100%; }
  .where > .anchor { min-width: 0; max-width: 100%; }
  .face { display: inline-flex; align-items: center; gap: 6px; max-width: 100%; padding: 7px 10px;
          border: 1px solid var(--moxi-border); border-radius: 7px; background: none; color: var(--moxi-text);
          font: 14px/18px var(--moxi-font-sans); text-align: start; overflow-wrap: anywhere; white-space: normal; }
  .face moxi-ui-icon { flex: none; color: var(--moxi-text-dim); }
  .face .v { margin-left: 2px; }
  .p { color: var(--moxi-text-dim); }
  .v { position: relative; top: 1px; margin-left: 6px; color: var(--moxi-text-dim); font-size: 15px; line-height: 0; }
  .menu { position: absolute; z-index: 2; left: 0; top: calc(100% + 8px); width: 420px; max-width: calc(100vw - 32px);
          padding: 0 0 6px; border: 1px solid var(--moxi-border); border-radius: 10px;
          background: var(--moxi-bg); color: var(--moxi-text); font: 14px/1.5 var(--moxi-font-sans);
          text-align: left; white-space: normal; }
  .find { display: block; width: 100%; padding: 11px 14px 10px; border: 0; border-bottom: 1px solid var(--moxi-border);
          outline: 0; background: none; color: var(--moxi-text); font: inherit; }
  .find::placeholder { color: var(--moxi-text-dim); opacity: 1; }
  .hint { margin: 0; padding: 7px 14px 0; color: var(--moxi-text-dim); }
  .others { display: grid; margin-top: 6px; }
  .row { display: grid; grid-template-columns: 20px 1fr auto; align-items: baseline; width: 100%; padding: 7px 14px;
         border: 0; background: none; color: var(--moxi-text); font: inherit; text-align: left; }
  .row:hover { background: var(--moxi-bg-hover); }
  .row .name { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .row .t { padding-left: 10px; color: var(--moxi-text-dim); font-variant-numeric: tabular-nums; }
  .row.d { color: var(--moxi-text-dim); }
  .above .sep { margin: 0 10px; }
  .pre { padding: 0; border: 0; background: none; color: var(--moxi-text); font: inherit; }
  .above { right: 0; display: flex; align-items: baseline; }
  .above > * { flex: none; }
  .above .grow { flex: 1 1 auto; min-width: 12px; }
  .trig .k { margin-right: 10px; }
  .trig .anchor.open > .pre { text-decoration: underline; text-decoration-color: var(--moxi-border-strong);
                              text-underline-offset: 4px; }
  .menu.pal, .menu.placem { width: 680px; max-width: min(100%, calc(100vw - 32px)); padding: 0; }
  .menu.pal.seat, .menu.pal.childpal { left: auto; right: 0; }
  .above .trig.kids { margin-left: 18px; }
  .pal.childpal .pr { grid-template-columns: 18px 160px 150px minmax(0, 1fr) 0 118px; cursor: default; }
  .kidgroup .kid .kept .grow { flex: 1; }
  .kidgroup .kid .kept button { color: var(--moxi-text-dim); }
  .kidgroup .kid .kept b { font-weight: 600; }
  .kidgroup .src code { font-family: var(--moxi-font-mono); font-size: 12px; }
  .callout { margin: 6px 0 2px; padding: 6px 10px; border-left: 3px solid var(--moxi-warn); font-size: 13px; line-height: 18px; }
  .callout p { margin: 0; }
  .grp { margin: 12px 0 2px; color: var(--moxi-text-dim); font-size: 12px; }
  .pal .phd { display: flex; align-items: baseline; gap: 10px; padding: 12px 14px 0; }
  .pal .phd b { font-weight: 600; }
  .pal .phd .psub { color: var(--moxi-text-dim); font-size: 13px; }
  .pal .close { display: none; margin-left: auto; }
  .pal .findrow, .placem .findrow { display: flex; align-items: center; gap: 12px; margin: 10px 14px 4px; padding-right: 10px;
                  border: 1px solid var(--moxi-border-strong); border-radius: 7px; }
  .pal .find, .placem .find { flex: 1 1 auto; min-width: 0; padding: 7px 10px; border: 0; font-size: 15px; }
  .pal .count, .placem .count { color: var(--moxi-text-dim); font-size: 13px; white-space: nowrap; }
  .pal .list { max-height: 374px; overflow: auto; padding: 4px 0; }
  .pr, .colh { display: grid; grid-template-columns: 18px 140px 120px minmax(0, 1fr) minmax(0, var(--next-col, auto)) 118px;
               align-items: baseline; column-gap: 0; padding: 0 14px; }
  .pal.names { --next-col: 160px; }
  .pr { min-height: 34px; line-height: 34px; cursor: pointer; }
  .pr.act { background: var(--moxi-bg-hover); }
  .pr.nopre { grid-template-columns: 18px 1fr; }
  .colh { padding-top: 6px; color: var(--moxi-text-dim); font-size: 12px; line-height: 16px; }
  .pr .nm, .pr .pj, .pr .d, .pr .r { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; padding-right: 10px; }
  .pr .pj, .pr .d { color: var(--moxi-text-dim); }
  .pr .d .dg { color: var(--moxi-danger); }
  .pr .d .at { display: none; }
  .pr .r { color: var(--moxi-text-dim); }
  .pr .r .fix { color: var(--moxi-warn); }
  .pr .r .fix + .run, .pr .r .fix + .nx { margin-left: 10px; }
  .pr .r .nx b { color: var(--moxi-text); font-weight: 400; }
  .pr .held { grid-column: 2 / -1; padding-bottom: 6px; color: var(--moxi-text-dim); font-size: 13px; line-height: 18px; }
  .changed .nw { white-space: nowrap; }
  .pr .dot, .placem .prow .dot { display: inline-block; width: 7px; height: 7px; margin-right: 6px; border-radius: 50%;
             background: var(--moxi-state-done); vertical-align: 1px; }
  .pr .acts { display: flex; justify-content: flex-end; gap: 14px; white-space: nowrap; }
  .menu.placem { width: 600px; max-width: calc(100vw - 32px); }
  .placem .mh { display: none; }
                 color: var(--moxi-text-dim); font: inherit; white-space: nowrap; }
  .placem .list { max-height: 374px; overflow: auto; padding: 4px 0; }
  .placem .prow { display: grid; grid-template-columns: 18px minmax(0, 220px) minmax(0, 1fr) auto 56px; align-items: baseline;
          min-height: 34px; padding: 0 14px; line-height: 34px; cursor: pointer; }
  .placem .prow.act { background: var(--moxi-bg-hover); }
  .placem .prow.wide .nm { grid-column: 2 / 4; }
  .placem .prow.wide .d { display: none; }
  .placem .prow .nm, .placem .prow .d { min-width: 0; padding-right: 10px; overflow-wrap: anywhere; white-space: normal; }
  .placem .prow .which { display: block; color: var(--moxi-text-dim); font-size: 13px; }
  .placem .prow .note { margin-left: 8px; color: var(--moxi-warn); }
  .placem .prow.off { cursor: default; }
  .placem .prow.off .nm { color: var(--moxi-text-dim); }
  .placem .gh { padding: 10px 14px 2px; color: var(--moxi-text-dim); font-size: 12px; font-weight: 600; }
  .placem .more { display: block; width: 100%; padding: 6px 14px 6px 32px; border: 0; background: none;
                  color: var(--moxi-text-dim); font: inherit; text-align: left; text-decoration: underline;
                  text-underline-offset: 3px; overflow-wrap: anywhere; }
  .placem .more:hover { color: var(--moxi-text); }
  .placem .prow .d, .placem .prow .r { color: var(--moxi-text-dim); }
  .placem .prow .r { padding-right: 10px; font-variant-numeric: tabular-nums; white-space: nowrap; }
  .placem .prow .acts { display: flex; justify-content: flex-end; }
  .placem .prow.act .tb { color: var(--moxi-text); }
  .placem .empty { margin: 0; padding: 10px 14px; color: var(--moxi-text-dim); overflow-wrap: anywhere; }
  .placem .empty .tb { color: var(--moxi-text); text-decoration: underline; text-underline-offset: 3px; }
  .tb { padding: 0; border: 0; background: none; color: var(--moxi-text-dim); font: inherit; text-decoration: none; }
  .pr.act .tb, .tb:hover { color: var(--moxi-text); }
  .pfoot { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: flex-end; gap: 6px 18px;
           padding: 9px 14px 10px; border-top: 1px solid var(--moxi-border); font-size: 13px; }
  .pfoot .anew { margin-right: auto; padding: 0; border: 0; background: none; color: var(--moxi-text); font: inherit; }
  .pfoot .fprob { flex: 1 1 100%; margin: 0; color: var(--moxi-warn); overflow-wrap: anywhere; }
  .pfoot .fprob .hint { display: inline; margin-left: 8px; padding: 0; color: var(--moxi-text-dim); }
  .keys { display: flex; gap: 14px; color: var(--moxi-text-dim); white-space: nowrap; }
  .keys kbd { margin-right: 4px; padding: 0 4px; border: 1px solid var(--moxi-border); border-radius: 4px;
              font: 12px var(--moxi-font-mono); }
  .changed a { color: var(--moxi-text); }
  .chip, .pchip, .tchip { padding: 8px 10px; border: 1px solid var(--moxi-border); border-radius: 7px; background: none;
          color: var(--moxi-text); font: 13px/1 var(--moxi-font-mono); white-space: nowrap; }
  .chip .v, .pchip .v, .tchip .v { margin-left: 8px; }
  .pchip.dg { color: var(--moxi-danger); }
  .open > .pchip, .open > .tchip { border-color: var(--moxi-border-strong); }
  .anchor.gone { position: absolute; top: 0; left: 0; visibility: hidden; pointer-events: none; }
  .menu.permm, .menu.toolsm { top: calc(100% + 6px); width: 360px; max-width: calc(100vw - 32px); padding: 6px 0 4px; }
  .permm .hd { padding: 6px 14px 0 34px; }
  .permm .row, .toolsm .row { grid-template-columns: 20px 1fr auto; padding: 6px 14px; }
  .permm .row .name, .toolsm .row .name { overflow: visible; white-space: normal; overflow-wrap: anywhere; }
  .permm .row .t { overflow-wrap: anywhere; }
  .permm .row:disabled { color: var(--moxi-text-dim); cursor: default; }
  .permm .row:disabled:hover { background: none; }
  .permm .row.dg .name { color: var(--moxi-danger); }
  .permm .ask { margin: 4px 14px 6px 34px; }
  .permm .line, .toolsm .line { padding: 4px 14px 4px 34px; overflow-wrap: anywhere; }
  .permm .line .t, .toolsm .line .t { color: var(--moxi-text-dim); }
  .permm [data-list="counted"], .toolsm [data-list="narrowing"] { margin-top: 4px; padding-top: 4px;
                                                                  border-top: 1px solid var(--moxi-border); }
  .permm .all { margin-top: 4px; border-top: 1px solid var(--moxi-border); }
  .toolsm .hint { padding: 6px 14px 4px 34px; overflow-wrap: anywhere; }
  .chip moxi-ui-harness, .model .row moxi-ui-harness { margin-right: 7px; }
  .model [data-list="harness"] .row { grid-template-columns: 20px auto 1fr; align-items: center; }
  .model [data-list="harness"] .row .name { overflow: visible; white-space: normal; overflow-wrap: anywhere; }
  .open > .chip { border-color: var(--moxi-border-strong); }
  .menu.model { z-index: 6; top: calc(100% + 6px); width: 440px; max-width: calc(100vw - 66px); padding: 8px 0 4px; }
  .cols { display: grid; grid-template-columns: 1.3fr 1fr 1fr; }
  .cols > div { min-width: 0; }
  .hd { padding: 0 10px 0 34px; color: var(--moxi-text-dim); font-size: 13px; line-height: 24px; }
  .model .row { grid-template-columns: 20px 1fr; padding: 6px 10px 6px 14px; }
  .model .find { margin-top: 4px; border-top: 1px solid var(--moxi-border); border-bottom: 0; }
  .box { display: flex; flex-direction: column; justify-content: space-between; min-height: 150px;
         padding: 16px 16px 12px; border: 1px solid var(--moxi-border); border-radius: 12px; }
  textarea { flex: 1 1 auto; width: 100%; min-height: 80px; margin: 0 0 8px; padding: 0; border: 0; outline: 0;
             resize: none; background: none; color: var(--moxi-text); font: inherit; font-size: 16px;
             line-height: 1.5; }
  textarea::placeholder { color: var(--moxi-text-dim); opacity: 1; }
  .boxrow { display: flex; justify-content: space-between; align-items: center; }
  .left { position: relative; display: flex; gap: 8px; align-items: center; min-width: 0; }
  .go { padding: 9px 16px; border: 0; border-radius: 7px; background: var(--moxi-accent);
        color: var(--moxi-on-accent); font: 600 14px/1 var(--moxi-font-sans); }
  .go:disabled, .more:disabled { cursor: default; opacity: 0.6; }
  .face:disabled, .pre:disabled, .chip:disabled, .pchip:disabled, .tchip:disabled, .opt:disabled,
  .plus:disabled { cursor: default; opacity: 0.5; }
  .past { display: flex; flex: none; gap: 10px; margin: 0 0 8px; color: var(--moxi-text-dim); font-size: 13px;
          line-height: 18px; }
  .past .k { flex: none; white-space: nowrap; }
  .past .f { min-width: 0; color: var(--moxi-text); overflow-wrap: anywhere; }
  .split { position: relative; display: inline-flex; flex: none; }
  .split .anchor { position: static; display: inline-flex; margin-left: 1px; }
  .split .go { border-radius: 7px 0 0 7px; white-space: nowrap; }
  .more { padding: 9px 10px; border: 0; border-radius: 0 7px 7px 0; background: var(--moxi-accent);
          color: var(--moxi-on-accent); font: 600 14px/1 var(--moxi-font-sans); }
  .more span { position: relative; top: 1px; font-size: 15px; line-height: 0; }
  .menu.run { left: auto; right: 0; width: 440px; max-width: calc(100vw - 49px); padding: 6px 0; }
  .run .row { grid-template-columns: 20px 112px 1fr; }
  .run .row .d { min-width: 0; color: var(--moxi-text-dim); overflow-wrap: anywhere; }
  .run .row.taken { color: var(--moxi-text-dim); cursor: default; }
  .run .row.taken:hover { background: none; }
  .menu.notesm { width: 440px; max-width: calc(100vw - 32px); padding: 6px 0; }
  .notesm .row { grid-template-columns: 20px minmax(0, 160px) 1fr; }
  .notesm .row .d { min-width: 0; padding-left: 10px; color: var(--moxi-text-dim); overflow-wrap: anywhere; }
  .notesm .row.taken { color: var(--moxi-text-dim); cursor: default; }
  .notesm .row.taken:hover { background: none; }
  .changed.notes .problem { color: var(--moxi-error); }
  .run hr { margin: 6px 0; border: 0; border-top: 1px solid var(--moxi-border); }
  .opt { padding: 8px 6px; border: 0; background: none; color: var(--moxi-text-dim); font: 14px/1 var(--moxi-font-sans);
         font-variant-numeric: tabular-nums; white-space: nowrap; }
  .opt.on { color: var(--moxi-text); }
  .opt.dg { color: var(--moxi-danger); font-weight: 600; }
  .lab { margin: 4px 0; color: var(--moxi-text-dim); font-size: 13px; line-height: 18px; }
  .pick { width: 100%; margin-bottom: 6px; padding: 6px 8px; border: 1px solid var(--moxi-border); border-radius: 7px;
    background: none; color: var(--moxi-text); font: inherit; font-size: 13px; }
  .pick:focus { border-color: var(--moxi-border-strong); outline: 0; }
  .nfield { display: flex; align-items: center; margin-bottom: 6px; border: 1px solid var(--moxi-border); border-radius: 7px; }
  .nfield.on, .nfield:focus-within { border-color: var(--moxi-border-strong); }
  .nfield input { flex: 1 1 auto; min-width: 0; padding: 6px 0 6px 10px; border: 0; outline: 0; background: none;
              color: var(--moxi-text); font: 13px/20px var(--moxi-font-sans); }
  .nfield input::placeholder { color: var(--moxi-text); opacity: 1; }
  .nfield > button { flex: none; padding: 6px 10px; border: 0; background: none; color: var(--moxi-text-dim); font-size: 15px;
                 line-height: 20px; }
  .tnote { margin: 0; padding: 0 44px 8px 0; color: var(--moxi-text-dim); font-size: 13px; line-height: 18px;
           overflow-wrap: anywhere; }
  .tnote button { padding: 0; border: 0; background: none; color: var(--moxi-text); font: inherit; }
  .tpl { margin: 8px 0 10px; padding-left: 12px; border-left: 1px solid var(--moxi-border); }
  .tl { display: grid; grid-template-columns: 60px minmax(0, 1fr); align-items: center; min-height: 29px; font-size: 13px; }
  .tl > .k { color: var(--moxi-text-dim); }
  .toks { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 6px; padding: 2px 0; }
  .tok { padding: 4px 7px; border: 1px solid var(--moxi-border-strong); border-radius: 6px; background: none;
         color: var(--moxi-text); font: 13px/1 var(--moxi-font-sans); }
  .pk { padding: 0; border: 0; background: none; color: var(--moxi-text); font: inherit; }
  .pk.d { margin-left: 4px; color: var(--moxi-text-dim); }
  .pk .v { font-size: 14px; }
  .plus { padding: 4px 6px; border: 0; background: none; color: var(--moxi-text-dim); font: 18px/1 var(--moxi-font-sans); }
  .open > .plus { color: var(--moxi-text); }
  .menu.plusm { top: calc(100% + 6px); width: 320px; padding: 6px 0 4px; }
  .plusm .row { grid-template-columns: 20px 1fr; padding: 7px 14px; }
  .plusm .row .d { display: block; color: var(--moxi-text-dim); font-size: 13px; line-height: 18px; }
  .plusm .row.none { color: var(--moxi-text-dim); cursor: default; }
  .plusm .row.none:hover { background: none; }
  .plusm .find { margin-top: 4px; border-top: 1px solid var(--moxi-border); border-bottom: 0; }
  textarea:disabled { color: var(--moxi-text-dim); cursor: default; }
  .changed .file { min-width: 0; overflow-wrap: anywhere; font-family: var(--moxi-font-mono); font-size: 13px; }
  .menu.nmenu { width: 260px; padding: 4px 0; }
  .menu.nmenu[data-menu="name-add"] { left: auto; right: 0; width: 200px; }
  .nmenu .row { grid-template-columns: 1fr auto; padding: 6px 14px; }
  .written { width: 100%; min-width: 0; padding: 2px 0; border: 0; border-bottom: 1px solid var(--moxi-border); outline: 0;
             background: none; color: var(--moxi-text); font: 11px/18px var(--moxi-font-mono); }
  .nref { margin: 2px 0 4px; color: var(--moxi-text); font-size: 13px; line-height: 18px; overflow-wrap: anywhere; }
  .btns { display: flex; justify-content: flex-end; gap: 18px; }
  .btns button { padding: 0; border: 0; background: none; color: var(--moxi-text); font: inherit; }
  .btns button:first-child { color: var(--moxi-text-dim); }
  .btns button:disabled { cursor: default; opacity: 0.5; }
  .fblock { min-width: 0; margin: 0 0 14px; border: 1px solid var(--moxi-border); border-radius: 6px; }
  .fblock h3 { margin: 0; padding: 10px 14px 2px; font-size: 14px; font-weight: 600; }
  .pfaults { margin: 0 0 14px; }
  .pfaults .fprob { margin: 0 0 6px; color: var(--moxi-warn); font-size: 13px; line-height: 18px; overflow-wrap: anywhere; }
  .pfaults .fprob .hint { margin-left: 8px; color: var(--moxi-text-dim); }
  .fr { display: grid; grid-template-columns: 104px minmax(0, 1fr) auto; align-items: baseline; gap: 0 10px; padding: 7px 14px; }
  .fr > span:first-child { min-width: 0; overflow-wrap: anywhere; }
  .fr .d { min-width: 0; color: var(--moxi-text-dim); overflow-wrap: anywhere; }
  .fr.dg .d, .fr.dg > span { color: var(--moxi-danger); }
  .fr button, .came button { padding: 0; border: 0; background: none; color: var(--moxi-text); font: inherit; }
  .fr .nref { grid-column: 1 / -1; margin: 2px 0 0; }
  .fnote { margin: 6px 0 0; padding: 9px 14px 10px; border-top: 1px solid var(--moxi-border); color: var(--moxi-text-dim);
           font-size: 13px; line-height: 18px; }
  .came { display: flex; justify-content: space-between; gap: 12px; margin-top: 6px; color: var(--moxi-text-dim);
          font-size: 13px; line-height: 18px; }
  .came.dg > span { color: var(--moxi-danger); }
  .changed { display: flex; justify-content: space-between; align-items: baseline; gap: 16px; margin: 10px 2px 0;
             color: var(--moxi-text-dim); font-size: 14px; line-height: 20px; }
  .changed .k { margin-right: 10px; }
  .changed b { color: var(--moxi-text); font-weight: 400; }
  .changed .sep { margin: 0 8px; }
  .changed button { flex: none; padding: 0; border: 0; background: none; color: inherit; font: inherit; }
  .dg, .changed b.dg { color: var(--moxi-danger); }
  .prow.dg moxi-ui-form { --moxi-text: var(--moxi-danger); }
  .ask { margin: 6px 0 2px; color: var(--moxi-text-dim); font-size: 13px; line-height: 18px; }
  .ask p { margin: 0; }
  .ask div { display: flex; gap: 14px; margin-top: 6px; }
  .ask button { padding: 0; border: 0; background: none; color: var(--moxi-text-dim); font: inherit; }
  .ask button.on { color: var(--moxi-text); font-weight: 600; }
  .panel { position: fixed; z-index: 5; top: 0; right: 0; bottom: 0; width: ${PANEL_WIDTH_PX}px; max-width: 100vw;
           padding: 20px 20px 0; overflow: auto; border-left: 1px solid var(--moxi-border);
           background: var(--moxi-bg); color: var(--moxi-text); font-size: 14px; }
  .panel[data-sheet] { display: flex; flex-direction: column; overflow: hidden; }
  .panel[data-sheet] .ssub { margin: -8px 0 12px; color: var(--moxi-text-dim); font-size: 13px; }
  .panel[data-sheet] .sheetbody { flex: 1 1 auto; min-height: 0; overflow: auto; }
  .panel[data-sheet] .sfoot { display: flex; flex: none; align-items: baseline; gap: 18px;
                              margin: 12px -20px 0; padding: 12px 20px; border-top: 1px solid var(--moxi-border); }
  .panel[data-sheet] .sfoot .grow { flex: 1; }
  .panel[data-sheet] .sfoot .askrm { color: var(--moxi-text-dim); }
  .panel[data-sheet] .sfoot button { padding: 0; border: 0; background: none; color: var(--moxi-text-dim); font: inherit; }
  .panel[data-sheet] .sfoot button[data-act="save"] { color: var(--moxi-text); }
  .panel[data-sheet] .sfoot button:disabled, .panel[data-sheet] .sfoot button.wait {
    cursor: default; opacity: 0.5; }
  .startfrom { display: flex; flex-direction: column; gap: 4px; }
  .startfrom.off { opacity: 0.6; }
  .startfrom .off-line { color: var(--moxi-warn); font-size: 13px; line-height: 18px; }
  .startfrom select { width: 100%; padding: 6px 8px; border: 1px solid var(--moxi-border); border-radius: 6px;
                      background: var(--moxi-bg); color: var(--moxi-text); font: inherit; }
  .src { display: flex; justify-content: space-between; gap: 12px; margin-top: 2px; color: var(--moxi-text-dim);
         font-size: 13px; line-height: 18px; }
  .src button, .kept button { padding: 0; border: 0; background: none; color: var(--moxi-text); font: inherit; }
  .kept { display: flex; flex-wrap: wrap; align-items: baseline; gap: 8px 12px; min-height: 29px; }
  .kept .k { color: var(--moxi-text-dim); }
  .kept .seq { min-width: 0; overflow-wrap: anywhere; }
  .kept .seq .nw { white-space: nowrap; }
  .kept .seq b { font-weight: 600; }
  .pbanner { margin: 0 0 12px; color: var(--moxi-warn); font-size: 13px; line-height: 18px; }
  .pbanner button { margin-left: 8px; padding: 0; border: 0; background: none; color: var(--moxi-text); font: inherit; }
  .sprob { margin: 4px 0 0; color: var(--moxi-error); font-size: 13px; line-height: 18px; }
  .ph { display: flex; justify-content: space-between; align-items: baseline; margin-bottom: 14px; }
  .ph b { font-size: 16px; font-weight: 600; }
  .close { padding: 0; border: 0; background: none; color: var(--moxi-text-dim); font: inherit; }
  .pfind { display: block; width: 100%; margin: 0 0 12px; padding: 6px 10px; border: 1px solid var(--moxi-border);
           border-radius: 7px; background: none; color: var(--moxi-text); font: inherit; }
  .pfind::placeholder { color: var(--moxi-text-dim); opacity: 1; }
  .cat, .sub { display: flex; justify-content: space-between; align-items: baseline; gap: 12px; width: 100%;
               border: 0; background: none; color: var(--moxi-text); font: inherit; text-align: left; }
  .cat { min-height: 38px; padding: 0; border-top: 1px solid var(--moxi-border); line-height: 38px; }
  .cat b { font-weight: 600; }
  .sub { min-height: 31px; padding: 0 0 0 16px; line-height: 31px; }
  .cat > span:first-child, .sub > span:first-child { flex: none; }
  .ar { display: inline-block; width: 16px; color: var(--moxi-text-dim); font-size: 13px; }
  .sum { min-width: 0; padding-bottom: 6px; color: var(--moxi-text-dim); line-height: 18px; text-align: right;
         overflow-wrap: anywhere; }
  .catbody { padding-bottom: 8px; }
  .subopen { padding: 0 0 4px 32px; }
  .loose { padding: 0 0 4px 16px; }
  .prow { padding: 6px 0; }
  .panel[data-sheet] [data-start-cost] { min-width: 0; }
  .panel[data-sheet] [data-start-cost] moxi-launcher-start-cost { display: block; min-width: 0; overflow: visible; }
  .at { display: flex; justify-content: space-between; gap: 12px; margin-bottom: 2px; color: var(--moxi-text-dim);
        font-size: 13px; line-height: 18px; }
  .tool { display: flex; justify-content: space-between; align-items: center; gap: 12px; min-height: 29px; }
  .tool .nm { min-width: 0; }
  .tool .nm i, .tool .rc { margin-left: 8px; color: var(--moxi-text-dim); font-size: 13px; font-style: normal; }
  .tool.dim .nm { color: var(--moxi-text-dim); }
  .rc { padding: 0; border: 0; background: none; font-family: inherit; }
  .tri { display: inline-flex; flex: none; }
  .tri button { padding: 4px 7px; border: 1px solid transparent; border-radius: 6px; background: none;
                color: var(--moxi-text-dim); font: 13px/1 var(--moxi-font-sans); }
  .tri button.s { border-color: var(--moxi-border-strong); color: var(--moxi-text); }
  .rules { padding: 0 0 4px 16px; }
  .rule { display: flex; align-items: baseline; gap: 10px; font-size: 13px; line-height: 24px; }
  .rule .re { min-width: 0; overflow-wrap: anywhere; font-family: var(--moxi-font-mono); }
  .rule .rl { flex: none; margin-left: auto; color: var(--moxi-text-dim); }
  .rule button { flex: none; padding: 0; border: 0; background: none; color: var(--moxi-text-dim); font: inherit; }
  .others { margin-top: 6px; }
  .others .oh { color: var(--moxi-text-dim); line-height: 29px; }
  .none { margin: 0; padding: 8px 0; border-top: 1px solid var(--moxi-border); color: var(--moxi-text-dim); }
  .said { margin: 10px 2px 0; font-size: 14px; line-height: 20px; overflow-wrap: anywhere; }
  .said p { margin: 0; }
  .said .dim { color: var(--moxi-text-dim); }
  .said .warning { color: var(--moxi-warn); }
  .said .open { margin-left: 6px; }
  .cloudnote { margin: 10px 2px 0; color: var(--moxi-text-dim); font-size: 14px; line-height: 20px; }
  .said a { color: inherit; }
  .said code { display: block; margin-top: 4px; font: 13px/1.5 var(--moxi-font-mono); user-select: all; }
  .shown { margin: 10px 2px 0; font-size: 14px; line-height: 20px; overflow-wrap: anywhere; }
  .shown p { margin: 0; }
  .shown .dim { color: var(--moxi-text-dim); }
  .shown .problem { color: var(--moxi-error); }
  .shown .copy .row { display: flex; width: auto; padding: 0; }
  .shown .copy .row:hover { background: none; }
  .again { display: flex; align-items: baseline; margin: 10px 2px 0; color: var(--moxi-text-dim); font-size: 14px;
            line-height: 20px; white-space: nowrap; }
  .again > .k { flex: none; margin-right: 10px; }
  .again .items { display: flex; min-width: 0; }
  .rec { position: relative; flex: 0 1 auto; min-width: 0; margin-right: 14px; }
  .rec:last-child { margin-right: 0; }
  .rec > button { display: inline-flex; align-items: baseline; max-width: 100%; padding: 0; border: 0; background: none;
                  color: inherit; font: inherit; text-align: left; }
  .rec > button b { min-width: 0; overflow: hidden; color: var(--moxi-text); font-weight: 400; text-overflow: ellipsis;
                    white-space: nowrap; }
  .rec > button.on b { text-decoration: underline; text-decoration-color: var(--moxi-text-dim); text-underline-offset: 3px; }
  .rec .t { flex: none; margin-left: 6px; font-variant-numeric: tabular-nums; }
  .card { position: absolute; z-index: 2; left: -14px; top: calc(100% + 8px); width: 400px; max-width: calc(100vw - 32px);
          padding: 11px 14px 10px; border: 1px solid var(--moxi-border-strong); border-radius: 10px;
          background: var(--moxi-bg); color: var(--moxi-text-dim); font-size: 14px; line-height: 20px; white-space: normal; }
  .card p { margin: 0; }
  .card .q { margin-bottom: 5px; color: var(--moxi-text); overflow-wrap: anywhere; }
  .card .r { display: flex; justify-content: space-between; gap: 12px; white-space: nowrap; }
  .card .r > span:first-child { min-width: 0; overflow: hidden; text-overflow: ellipsis; }
  .card .l { overflow-wrap: anywhere; }
  .card .l .k { margin-right: 8px; }
  .card .l b { color: var(--moxi-text); font-weight: 400; }
  .card .l b.dg { color: var(--moxi-danger); }
  .card hr { margin: 9px -14px 8px; border: 0; border-top: 1px solid var(--moxi-border); }
  .card .act { color: var(--moxi-text); }
  .card .cant { color: var(--moxi-text); overflow-wrap: anywhere; }
  .runs { margin: 0 0 10px; color: var(--moxi-text-dim); font-size: 14px; line-height: 20px; }
  .runs p { margin: 0; }
  .runs .q { margin-bottom: 5px; color: var(--moxi-text); overflow-wrap: anywhere; white-space: pre-wrap; }
  .runs .r { display: flex; flex-wrap: wrap; justify-content: space-between; column-gap: 12px; }
  .runs .r > span, .runs p { min-width: 0; overflow-wrap: anywhere; }
  .runs .l .k { margin-right: 8px; }
  .runs .l b { color: var(--moxi-text); font-weight: 400; }
  .runs .l b.dg { color: var(--moxi-danger); font-weight: 600; }
  .runs .cant { color: var(--moxi-text); }
  :focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: 2px; }
  textarea:focus-visible, .find:focus-visible, .panel[data-sheet]:focus-visible { outline: 0; }
  [hidden] { display: none; }
  /* These two margins belong together: in a window wider than 720px the where line is one
     row of 20px, 10px above the box, inside the top margin the box keeps before the line is
     drawn, so the box does not move when it is. That margin leaves at least 12px between the
     line's top and whatever stands above it (Home's count line, or its opened list). Beside
     Home's side panel the piece can be narrow: there the line and the box's buttons go on to
     a second row, which moves the box down, and neither runs out under the panel. */
  @media (min-width: 721px) {
    :host { margin-top: 44px; }
    .above { position: relative; bottom: auto; flex-wrap: wrap; row-gap: 4px; margin: -30px 0 10px; white-space: normal;
             overflow-wrap: anywhere; }
    .above > * { max-width: calc(100% - 18px); }
    .above .k { white-space: nowrap; }
    .boxrow { flex-wrap: wrap; row-gap: 8px; }
    .left { flex-wrap: wrap; row-gap: 8px; }
    .split { margin-left: auto; }
  }
  @media (max-width: 720px) {
    .above { position: relative; margin-bottom: 10px; white-space: normal; overflow-wrap: anywhere; }
    .above .k { white-space: nowrap; }
    .box { height: auto; min-height: 150px; }
    textarea { min-height: 64px; }
    .boxrow { flex-wrap: wrap; justify-content: flex-end; row-gap: 10px; }
    .left { flex: 1 0 100%; flex-wrap: wrap; row-gap: 10px; }
    .chip, .pchip, .tchip, .opt, .plus { min-height: 32px; }
    .run .row { grid-template-columns: 20px 96px 1fr; }
    .above { flex-wrap: wrap; row-gap: 4px; }
    .above > .anchor { max-width: 100%; }
    .above .grow { display: none; }
    .above .trig.seat { flex: 1 0 100%; }
    .menu.pal { position: fixed; z-index: 6; inset: 0; display: flex; flex-direction: column; width: auto; max-width: none;
                border: 0; border-radius: 0; }
    .pal .phd { flex-wrap: wrap; row-gap: 2px; padding: 18px 16px 0; }
    .pal .phd b { font-size: 16px; }
    .pal .phd .psub { order: 3; flex: 1 0 100%; }
    .pal .close { display: inline; order: 2; }
    .pal .findrow { margin: 10px 16px 4px; }
    .pal .list { flex: 1 1 auto; max-height: none; padding: 6px 0; }
    .colh, .keys, .pal .count { display: none; }
    .pr { grid-template-columns: minmax(0, 1fr) auto; grid-template-areas: "nm r" "d a"; row-gap: 2px; column-gap: 12px;
          padding: 8px 16px; line-height: 20px; }
    .pr.nopre { grid-template-columns: 1fr; grid-template-areas: "nm"; }
    .pr .tick, .pr .pj { display: none; }
    .pr .nm { grid-area: nm; }
    .pr .r { grid-area: r; padding-right: 0; font-size: 13px; text-align: right; }
    .pr .d { grid-area: d; padding-right: 0; font-size: 13px; white-space: normal; }
    .pr .d .at { display: inline; }
    .pr .acts { grid-area: a; font-size: 14px; }
    .pr .held { grid-column: 1 / -1; padding-bottom: 4px; }
    .pr .tb { color: var(--moxi-text); }
    .pfoot { padding: 12px 16px; }
    .menu.placem { position: fixed; z-index: 6; inset: 0; display: flex; flex-direction: column;
                width: auto; max-width: none; border: 0; border-radius: 0; }
    .placem .mh { display: flex; align-items: baseline; gap: 10px; padding: 18px 16px 0; }
    .placem .mh b { font-size: 16px; font-weight: 600; }
    .placem .mh .close { margin-left: auto; color: var(--moxi-text); }
    .placem .findrow { margin: 10px 16px 4px; }
    .placem .count, .placem .pfoot { display: none; }
    .placem .list { flex: 1 1 auto; max-height: none; padding: 6px 0; }
    .placem .empty { padding: 10px 16px; }
    .placem .prow { grid-template-columns: minmax(0, 1fr) auto; grid-template-areas: "nm r" "d a"; row-gap: 2px; column-gap: 12px;
            padding: 8px 16px; line-height: 20px; }
    .placem .prow .tick { display: none; }
    .placem .prow .nm, .placem .prow.wide .nm { grid-area: nm; }
    .placem .prow[data-current="true"] .nm::after { content: " ✓"; }
    .placem .prow .r { grid-area: r; padding-right: 0; font-size: 13px; text-align: right; }
    .placem .prow .d { grid-area: d; padding-right: 0; font-size: 13px; white-space: normal; overflow-wrap: anywhere; }
    .placem .prow .d:empty { display: none; }
    .placem .prow .acts { grid-area: a; font-size: 14px; }
    .fr { grid-template-columns: 1fr auto; }
    .fr .d { grid-row: 2; grid-column: 1 / 3; }
    .again { position: relative; display: grid; grid-template-columns: auto 1fr; margin-top: 6px; }
    .again > .k { padding: 6px 0; }
    .again .items { display: block; }
    .rec { position: static; display: block; margin-right: 0; }
    .rec > button { display: flex; justify-content: space-between; width: 100%; padding: 6px 0; }
    .rec .card { left: 0; width: auto; right: 0; max-width: none; }
    .panel[data-sheet] { inset: 0; width: auto; border: 0; }
    .cols { grid-template-columns: 1fr 1fr; }
    .cols > [data-list="harness"] { grid-column: 1 / -1; margin-bottom: 6px; }
  }
`;

/** A preview drawn under the box: the answer, the request it was made for, where the
 * button said it runs, and the press it belongs to. */
interface Shown {
  preview: Preview;
  body: LaunchBody;
  run: Run;
  mine: number;
}

export class LauncherPrompt extends LitElement {
  static styles = [STYLES, TITLE_STYLES, PREVIEW_STYLES, CARD_STYLES];

  static properties = {
    brief: { state: true },
    pick: { state: true },
    places: { state: true },
    menu: { state: true },
    whole: { state: true },
    agents: { state: true },
    fields: { state: true },
    chosen: { state: true },
    older: { state: true },
    targets: { state: true },
    picked: { state: true },
    flight: { state: true },
    unread: { state: true },
    panel: { state: true },
    query: { state: true },
    opened: { state: true },
    options: { state: true },
    pending: { state: true },
    presets: { state: true },
    problems: { state: true },
    preset: { state: true },
    running: { state: true },
    finding: { state: true },
    active: { state: true },
    baseFields: { state: true },
    filled: { state: true },
    last: { state: true },
    recents: { state: true },
    pointed: { state: true },
    card: { state: true },
    againCard: { state: true },
    named: { state: true },
    signins: { state: true },
    draft: { state: true },
    titleOpen: { state: true },
    nameSaid: { state: true },
    saving: { state: true },
    briefFile: { state: true },
    handoff: { state: true },
    fileField: { state: true },
    pasts: { state: true },
    shown: { state: true },
    previewSaid: { state: true },
    copiedShown: { state: true },
    sendFor: { state: true },
    sheet: { state: true },
    childSheet: { state: true },
    childPresets: { state: true },
    defaultChildren: { state: true },
    leftOut: { state: true },
    sheetNamesRead: { state: true },
    agentNames: { state: true },
    heldPlaces: { state: true },
    relabel: { state: true },
    toolsGone: { state: true },
    notesRead: { state: true },
    notesPicks: { state: true },
  };

  /** The box's text. */
  brief = "";
  /** Where the launch starts; null until the places are read. */
  pick: Pick | null = null;
  places: Place[] = [];
  /** The menu that is open: the line's (`where`), the chip's (`chip`), the button's
   * (`run`), or none. */
  menu: "" | "where" | "chip" | "run" | "projects" | "seats" | "children" | "name-add" | "name-date" | "plus"
    | "notes" | "perm" | "tools" = "";
  /** The groups of the place menu shown whole, past their cut. */
  whole: ReadonlySet<Group> = new Set();
  /** `/api/agents`' answer as the place menu last read it; null before one or when it failed. */
  agents: Agents | null = null;
  /** Whether the place menu's last read of `/api/agents` failed. */
  #agentsFailed = false;
  /** Which read of `/api/agents` is the newest. */
  #agentsAsked = 0;
  /** Whether the find field says `Type a folder path`, after `Another folder`. */
  #typing = false;
  /** The form's fields for the harness, filled from `/api/form`; empty until both are read. */
  fields: FieldDescriptor[] = [];
  /** The model and the effort set in the chip's menu, null for one emptied there. */
  chosen: Record<string, FormValue> = {};
  /** The field for a model's full name is open. */
  older = false;
  /** Where a launch may run, as last read; null until the first read answers. */
  targets: Targets | null = null;
  /** The choice made in the button's menu; null is the listing's default. */
  picked: Run | null = null;
  /** The launch the button started, and the lines under the box. */
  flight: Flight = IDLE;
  /** Why the launch form could not be read, when it could not. */
  unread = "";
  /** The Options panel is open. */
  panel = false;
  /** The text in the panel's find field. */
  query = "";
  /** The panel's open groups, by key, and open subgroups, by `<group key>/<subgroup>`. */
  opened: ReadonlySet<string> = new Set();
  /** The values set in the panel, by row; a row not named here keeps what the form is
   * filled with. */
  options: Record<string, FormValue> = {};
  /** A value that can do harm, picked in its row and waiting for `Turn on`. */
  pending: Pending | null = null;
  /** The seats and project presets `/api/presets` lists; empty until it answers. */
  presets: Preset[] = [];
  /** What `presets.check` finds wrong, as `/api/presets` last answered. */
  problems: PresetProblem[] = [];
  /** The launches running now, newest first, as `/api/running` or the topic `running` last
   * gave them; empty until one answers. */
  running: RunningEntry[] = [];
  /** The text in the open palette's find field. */
  finding = "";
  /** The open palette's active row: 0 is the first row drawn. */
  active = 0;
  /** The preset the launch starts from: a seat, a project preset, or none. */
  preset: Choice = NO_PRESET;
  /** The same harness's form read with no preset, whose fill is each row's usual value;
   * the form's own fields while no preset is applied. */
  baseFields: FieldDescriptor[] = [];
  /** The values filled from the last launch and left as they were, by row; `harness` when the
   * harness was filled too. */
  filled: Record<string, FormValue> = {};
  /** The last launch the fill was made from, with the key it was read for; with nothing
   * filled, the answer whose comms identities a harness picked by hand fills; null with none. */
  last: (Last & { key: LastKey }) | null = null;
  /** The earlier launches `Run again` lists, newest first; empty until read. */
  recents: Recent[] = [];
  /** The recent the pointer or the focus is on; "" for none. */
  pointed = "";
  /** The latest answer read for a recent's card. */
  card: Card | null = null;
  /** What the earlier launch an `again` address names runs now, by `/api/recent`, with the
   * default it was read with; null until that read answers. Apart from `card`, which a
   * recent under the box replaces. */
  againCard: Card | null = null;
  /** The session name as `/api/name` last answered, for the template being edited while one is. */
  named: Named | null = null;
  /** Each account's sign-in state, by id, as `/api/accounts` last answered for the form's
   * harness; empty where the page server sends none. */
  signins: Record<string, string> = {};
  /** The template being edited in the name's editor; null while it is closed. */
  draft: Draft | null = null;
  /** The title's popup is open, and the name's editor with it is drawn there, not in the panel. */
  titleOpen = false;
  /** Why the last save of a template did not write, in the shell's words; "" for none. */
  nameSaid = "";
  /** A template is being saved. */
  saving = false;
  /** The brief file set through the `+`; "" for none, when the box's text is the first turn. */
  briefFile = "";
  /** The handoff set through the `+`: a path, "" for one cleared, null to send the one the
   * form is filled with. */
  handoff: string | null = null;
  /** Which of the `+` menu's path fields is open: the brief file's, the handoff's, or none. */
  fileField: "" | "brief" | "handoff" = "";
  /** The past sessions the `+` menu read when it opened; null until that read answers. */
  pasts: Past[] | null = null;
  /** The preview `Preview` in the button's menu drew under the box; null for none, or while
   * one is read. */
  shown: Shown | null = null;
  /** While a preview is read, `Previewing…`; after one that failed, why; else "". */
  previewSaid = "";
  /** What a copy of the preview's command did: its key once copied, `!<key>` when the
   * browser refused. */
  copiedShown = "";
  /** The preset whose inline brief `Send it too` sends, by its key; null for none. */
  sendFor: string | null = null;
  /** The side sheet open on one preset; null while it is closed. */
  sheet: Sheet | null = null;
  /** The side sheet open on one child preset; null while it is closed. */
  childSheet: ChildSheet | null = null;
  /** Every child preset `/api/presets` lists, shipped and the user's; empty until it answers. */
  childPresets: ChildSummary[] = [];
  /** The children `[defaults]` attaches to every launch, as `/api/presets` lists them. */
  defaultChildren: ChildAttachment[] = [];
  /** The children left out of this launch alone, by name; emptied when another preset is applied. */
  leftOut: string[] = [];
  /** The harness the child sheet's form is drawn for: the one a launch with no preset takes. */
  #childHarness = "";
  /** The names `/api/agent-names` gave the open project preset's sheet; null for none. */
  sheetNamesRead: SheetNames | null = null;
  /** The project presets' name sequences and seat presets' held states from `/api/agent-names`. */
  agentNames: AgentNames | null = null;
  /** Where sessions shows each live session comms' roster names. */
  heldPlaces: HeldPlaces = NO_HELD_PLACES;
  /** A taken-name relabel waiting for a second button press; null when none is active. */
  relabel: NameRelabel | null = null;
  /** The Tools chip has left the box's row, which is too narrow for it; what it says stays
   * in Options. Never at 720 px and under, where the row wraps instead. */
  toolsGone = false;
  /** Measures the box's row as its width changes, for the Tools chip. */
  #rowWatch: ResizeObserver | null = null;
  /** The press `previewSaid` belongs to. */
  #saidMine = 0;
  #agentNamesAsked = 0;
  #heldAsked = 0;
  /** The comms name the open card checks in the roster when it has no seat. */
  #cardRosterName = "";
  #sheetNamesAsked = 0;
  /** The names read the sheet last asked for; null for none. */
  #sheetNamesPath: string | null = null;
  #pastsAsked = 0;
  /** Who the page server launches as, by `/api/places`; "" until it is read. */
  #actor = "";
  /** The brief file sent with the press; null when none was. */
  #sentFile: string | null = null;
  /** The handoff the piece held at the press: one set through the `+`, or "" for one cleared;
   * null when it followed the form's fill. */
  #sentHandoff: string | null = null;
  #nameAsked = 0;
  /** The query the latest read of the name was for; null to read it again at the next update. */
  #nameKey: string | null = null;
  /** The query `named` answers; null while `named` is. */
  #namedFor: string | null = null;
  /** The editor was opened before the name was read: it opens on the template once the read
   * answers. */
  #draftWaits = false;
  #recentsAsked = 0;
  #cardAsked = 0;
  /** A click on a recent is reading what it runs. */
  #again = false;
  /** The query the latest read of the last launch was for; undefined until the piece reads
   * one after it connects. */
  #lastQuery: string | null | undefined = undefined;
  #lastAsked = 0;
  /** The Notes line's choices for its place: undefined while they are read, null when the
   * read failed. */
  notesRead: NotesChoices | null | undefined = undefined;
  /** The picks on the Notes line, held for this visit. */
  notesPicks: NotesPicks = NOTES_DEFAULT;
  /** The place the latest read of the notes choices was for; null while there is no line. */
  #notesQuery: string | null = null;
  /** The place the picks were last read for, so a move picks the own row again. */
  #notesPlace: string | null = null;
  #notesAsked = 0;
  /** The read of the last launch for the line's key has answered. */
  #lastRead = false;
  /** The last launch read, waiting for the form for the applied preset to fill over. */
  #waiting: (Last & { key: LastKey }) | null = null;
  /** The harness the fill asked the form to be read for, while it waits for that form. */
  #fillHarness = "";
  /** When the read that gave the listing was asked, by the page's clock; 0 when the last
   * read failed or left the slots unread, so the next press reads again. */
  #targetsAt = 0;
  #targetsAsked = 0;
  /** The latest read of the listing asked. */
  #targetsRead: Promise<void> = Promise.resolve();
  /** Counts presses, so an answer for an earlier launch is dropped. */
  #pressed = 0;
  /** The box's text when the button or `Continue the last session` was pressed; null for a
   * recent run again, or a launch or resume with a brief file, which send none of it. */
  #sent: string | null = "";
  /** The values that can do harm turned on when the button was pressed, by row. */
  #sentOn: Record<string, string> = {};
  /** The name typed for the launch the button was pressed for, by row; empty for none. */
  #sentName: Record<string, string> = {};
  /** Reads the name again each minute while its template follows the clock and the page is shown. */
  #clockTimer: ReturnType<typeof setInterval> | undefined;
  #followTimer: ReturnType<typeof setInterval> | undefined;
  #followSince = 0;
  #stops: (() => void)[] = [];
  #catalog: Catalog | null = null;
  #form: Form | null = null;
  /** The agent whose pick opened Options and whose card the user closed Options on: a pick of
   * the same agent again leaves Options closed, a pick of another opens it. */
  #keptClosed: string | null = null;
  /** The agent last picked in the box's menu, which the Options word names for a screen
   * reader while its card is on. */
  #menuAgent: string | null = null;
  /** The preset the form was read for. */
  #formChoice: Choice = NO_PRESET;
  /** The form read with no preset for the form's harness; null while it is the form. */
  #base: Form | null = null;
  #presetsRead = false;
  #presetsAsked = 0;
  /** The latest presets read that has answered, whatever it said. */
  #presetsAnswered = 0;
  /** The presets read needed to look for the seat of a project on the line. */
  #linePresetsAsked = 0;
  /** Whether the place on the line has filled since its seat was last looked for
   * (`#applyLineSeat`). */
  #lineFilled = false;
  /** The key of the project whose filled comms name applied the seat applied now; null
   * while no seat is applied that way. */
  #lineKey: string | null = null;
  /** The key of the project a seat was taken off on by hand, which applies none again
   * until another place is picked; null for none. */
  #lineOff: string | null = null;
  /** The preset a row's `Launch` picked, launched once the reads under way at the press end;
   * null for none. */
  #launchOnce: Choice | null = null;
  #runningAsked = 0;
  /** Counts `/api/form` reads, so only the latest one's answer is drawn. */
  #asked = 0;
  /** The latest `/api/form` read has not ended yet. */
  #formIn = false;
  /** The comms name the latest `/api/form` read was asked under; "" for none. */
  #identityAsked = "";
  /** The launch target the rows were last built for (`#refill`); null before they are. */
  #rowsFor: string | null = null;
  /** The address this piece was opened through; null on Home itself. Read once, when it connects. */
  #address: BoxAddress | null = null;
  /** The past session a resume address names, once that read has answered; null when it names none. */
  #resume: Past | null = null;
  /** Whether that read has answered since the last press. The resume button stays off until
   * it has: a resume makes the session live, so what the last read said goes stale. */
  #resumeRead = false;
  /** The number of the session's read asked last, so an older answer is dropped. */
  #resumeAsked = 0;
  /** Whether a launch running now held the session at the last value of `running`; null
   * before the first. */
  #resumeRunning: boolean | null = null;
  /** The past-sessions entry of the launch an `again` address names, for when and where it
   * ran; null until read, or when the read gave none. */
  #againPast: Past | null = null;
  #againAsked = 0;
  /** The default the latest read of `againCard` was asked with; null before the first. */
  #againFor: Run | null = null;
  /** The name address's identity has been set, so an edit of it stands. */
  #nameHeld = false;
  /** The identity option still comes from the pick or address. */
  #nameFromAddress = false;
  /** Whether the presets have been read for a name address, so whether its name is a
   * seat's is known; and whether it is, so the box opened on that seat, whose preset gives
   * the comms name (not a seat that sets none, opened by its preset name). */
  #nameChecked = false;
  #nameSeat = false;
  /** The comms name the address fills once it is followed, held so the fill leaves it; null
   * for none. */
  #addressName: string | null = null;
  /** Whether a seat or project preset address has been followed, or given up once the user
   * picked a preset or a place, so it is not followed again. */
  #followed = false;
  /** Whether the user picked a preset or a place since the piece connected, or a project
   * added on the page went on the line. */
  #touched = false;
  /** The project last added on the page, while it has a lead and the line is where the add
   * put it; null once a place or a preset is picked by hand. Its lead fills first. */
  #added: (AddedProject & { lead: string }) | null = null;
  /** Counts the projects added on the page, so a places read asked before one is read again. */
  #addedSeen = 0;
  /** The comms name the page's address gave was let go of for an added project's lead. */
  #nameLeft = false;
  /** Whether the places have been read once since the piece connected, so a preset's place
   * can be worked out. */
  #placed = false;
  /** Why the last read of the presets can't say which presets there are; null when it can. */
  #presetsWhy: string | null = null;
  /** The line in the box when the address can't be followed; null for none. */
  #addressNote: string | null = null;
  /** Whether projects is there, worked out once when the piece connects. */
  #withProjects = false;
  /** The user's home folder as the page server names it, drawn as `~`. */
  #home = "";
  /** The projects rows and the kept inbox folders, as `/api/places` last listed them, and
   * why either could not be read. */
  #known: Known = { listed: null, inbox: null };
  #unread = "";
  #opened = 0;
  /** Counts sheet reads and saves, so an answer for a sheet that has since closed is dropped. */
  #sheetAsked = 0;
  /** Counts child sheet opens and saves, so an answer for a child sheet since closed is dropped. */
  #childAsked = 0;

  #shown = (): void => {
    // The name's clock stops while the page is hidden and reads the name again once it is shown.
    if (document.visibilityState !== "visible") {
      this.#stopClock();
      return;
    }
    this.#nameKey = null;
    this.requestUpdate();
    void this.#readTargets();
    this.#readUnread();
    if (this.#address?.state === "again") void this.#readAgain();
  };

  /** Moves each open menu inside the page's edges, by `MENU_EDGE_PX`: the title's popup and
   * a menu open inside it, outer first. The place menu first hangs from the box's left edge,
   * as wide as the box up to `PLACE_MENU_PX`. */
  #clampMenu = (): void => {
    for (const menu of this.renderRoot.querySelectorAll<HTMLElement>(".anchor.open > .menu")) {
      menu.style.left = "";
      menu.style.width = "";
      // A palette that fills a narrow page has no edge to keep.
      if (getComputedStyle(menu).position === "fixed") continue;
      menu.style.transform = "";
      const frame = this.renderRoot.querySelector(".box")?.getBoundingClientRect();
      const from = menu.offsetParent?.getBoundingClientRect();
      if (menu.classList.contains("placem") && frame !== undefined && from !== undefined) {
        menu.style.left = `${frame.left - from.left}px`;
        menu.style.width = `${Math.min(PLACE_MENU_PX, frame.width)}px`;
      }
      const box = menu.getBoundingClientRect();
      let shift = Math.min(0, innerWidth - MENU_EDGE_PX - box.right);
      if (box.left + shift < MENU_EDGE_PX) shift = MENU_EDGE_PX - box.left;
      if (shift !== 0) menu.style.transform = `translateX(${shift}px)`;
    }
  };

  #outside = (event: Event): void => {
    const path = event.composedPath();
    const open = this.renderRoot.querySelector(".anchor.open");
    if (open !== null && !path.includes(open)) this.menu = "";
    const title = this.renderRoot.querySelector("[data-title] > .anchor");
    if (this.titleOpen && title !== null && !path.includes(title)) this.#closeTitle(false);
  };

  /** Takes a project added on the page: reads the places again, puts the project on the
   * line with no preset, and has its lead fill the comms name, over a name set by hand or
   * given by the address. The box's text and the caret stay. A box open on a session to
   * resume or on an earlier launch, and one where projects is not there, stay as they are;
   * a detail that can't be read is passed over. */
  #onAdded = (event: Event): void => {
    const added = addedProject((event as CustomEvent<unknown>).detail);
    if (added === null || this.#onPast || !installed(PROJECTS) || (this.#placed && !this.#withProjects)) return;
    this.#addedSeen += 1;
    this.#touched = true;
    this.#launchOnce = null;
    this.relabel = null;
    this.#lineOff = null;
    this.#added = added.lead === null ? null : { key: added.key, lead: added.lead };
    if (added.lead !== null) this.#dropName();
    const pick: Pick = { kind: "project", key: added.key };
    this.pick = pick;
    this.#apply(NO_PRESET);
    // A line that named this key already reads its fill again, for the lead.
    const query = lastQuery(this.preset, pick);
    if (query === this.#lastQuery) this.#readLast(query);
    if (!isSheetAddress(this.#address)) {
      this.#linePresetsAsked = this.#presetsAsked + 1;
      void this.#readPresets();
    }
    void this.#readPlaces();
  };

  /** Lets go of the address's comms name, and of one set in the panel unless
   * `onlyAddress` is set. */
  #dropName(onlyAddress = false): void {
    this.#addressName = null;
    this.#nameLeft = true;
    if (onlyAddress && !this.#nameFromAddress) return;
    this.#nameFromAddress = false;
    if (this.pending?.name === "identity") this.pending = null;
    if (Object.hasOwn(this.options, "identity")) {
      this.options = Object.fromEntries(Object.entries(this.options).filter(([name]) => name !== "identity"));
    }
  }

  /** The lead that goes first in the fill read for `query`: the added project's, while the
   * query names that project alone; null for none. */
  #leadFor(query: string): string | null {
    const added = this.#added;
    return added !== null && query === lastQuery(NO_PRESET, { kind: "project", key: added.key }) ? added.lead : null;
  }

  connectedCallback(): void {
    super.connectedCallback();
    document.addEventListener(PROJECT_ADDED_EVENT, this.#onAdded);
    document.addEventListener("pointerdown", this.#outside);
    document.addEventListener("visibilitychange", this.#shown);
    window.addEventListener("resize", this.#clampMenu);
    // Every launch through the launcher writes the log, and may take or free a slot.
    let launchesRead = false;
    this.#stops.push(subscribe("launcher", "launches", () => {
      void this.#readTargets();
      this.#readRecents(this.#lastQuery ?? null);
      // The first value is the log snapshot. Opening an again address reads its own card.
      if (launchesRead) void this.#readAgain();
      launchesRead = true;
      // A name holding the number among live launches takes the next free one.
      this.#nameKey = null;
      this.requestUpdate();
    }));
    // Which seats run follows the launches running now.
    this.#stops.push(subscribe("launcher", "running", (data) => this.#takeRunning(data)));
    this.#lastQuery = undefined;
    this.#address = boxAddress(location.pathname);
    this.againCard = null;
    this.#againPast = null;
    // A project address sets the place before the read returns. The project's filled name
    // can then apply its seat. A name address takes the place from the read or its seat.
    if (this.#address?.state === "project") this.pick = { kind: "project", key: this.#address.id };
    void this.#open();
    // The place menu's agents are read here too, so its rows are there when it opens.
    void this.#readAgents();
    void this.#readCatalog();
    void this.#readForm("");
    void this.#readTargets();
  }

  disconnectedCallback(): void {
    super.disconnectedCallback();
    this.#rowWatch?.disconnect();
    this.#rowWatch = null;
    document.removeEventListener(PROJECT_ADDED_EVENT, this.#onAdded);
    document.removeEventListener("pointerdown", this.#outside);
    document.removeEventListener("visibilitychange", this.#shown);
    window.removeEventListener("resize", this.#clampMenu);
    for (const stop of this.#stops.splice(0)) stop();
    this.#opened += 1;
    this.#asked += 1;
    this.#targetsAsked += 1;
    this.#lastAsked += 1;
    this.#recentsAsked += 1;
    this.#cardAsked += 1;
    this.#againAsked += 1;
    this.#againFor = null;
    this.#nameAsked += 1;
    this.#pastsAsked += 1;
    this.#runningAsked += 1;
    this.#sheetAsked += 1;
    this.#agentNamesAsked += 1;
    this.#agentsAsked += 1;
    this.#heldAsked += 1;
    this.#sheetNamesAsked += 1;
    this.#sheetNamesPath = null;
    this.#launchOnce = null;
    this.#nameKey = null;
    this.#stopClock();
    this.#pressed += 1;
    this.#stopFollow();
    if (this.panel || this.sheet !== null || this.childSheet !== null) {
      this.panel = false;
      this.sheet = null;
      this.childSheet = null;
      this.#side(0);
    }
  }

  /** Builds the rows again once the launch target of the place the button launches in is
   * another than they were built for, before any row is read. Then lets go of each value
   * set on a row the panel no longer draws, once that place, or the form, is another, and
   * of `Send it too` once another preset is applied. */
  protected willUpdate(changed: Map<string, unknown>): void {
    if (changed.has("preset")) this.sendFor = sendForAt(this.sendFor, this.preset);
    if (changed.has("targets")) this.#readAgainAtDefault();
    // The rows answer for the place the button launches in: built again once it is another.
    if (this.#form !== null && this.#rowsFor !== this.#target) this.#refill();
    const query = lastQuery(this.preset, this.pick);
    if (query !== this.#lastQuery) {
      this.#readLast(query);
      this.#readRecents(query);
    }
    const notesAt = this.#notesAt;
    if (notesAt !== this.#notesQuery) this.#readNotes(notesAt);
    if (!["fields", "targets", "picked", "options"].some((name) => changed.has(name))) return;
    const mode = this.#mode;
    if (mode === undefined || this.fields.length === 0) return;
    const fixedNames = new Set(this.#lockedFixed.map((item) => item.name));
    const kept = keptOptions(this.options, this.fields as PanelField[], mode, fixedNames);
    if (Object.keys(kept).length !== Object.keys(this.options).length) this.options = kept;
    const held = this.pending?.name;
    if (held !== undefined && (!panelFields(this.fields as PanelField[], mode).some((field) => field.name === held)
                               || fixedNames.has(held))) {
      this.pending = null;
    }
  }

  protected updated(changed: Map<string, unknown>): void {
    if (this.menu !== "" || this.titleOpen) this.#clampMenu();
    const row = this.renderRoot.querySelector<HTMLElement>(".boxrow");
    if (this.#rowWatch === null && row !== null && typeof ResizeObserver !== "undefined") {
      this.#rowWatch = new ResizeObserver(this.#fitTools);
      this.#rowWatch.observe(row);
    }
    this.#fitTools();
    this.#launchPicked();
    this.#holdName();
    const cardRosterName = this.panel && this.#currentForm && this.preset.kind !== "seat" ? this.#identity : "";
    if (cardRosterName !== this.#cardRosterName) {
      this.#cardRosterName = cardRosterName;
      void this.#readHeldPlaces();
    }
    const side = ["panel", "sheet", "childSheet"].some((name) => changed.has(name) && changed.get(name) !== undefined);
    if (side) this.#side(this.panel || this.sheet !== null || this.childSheet !== null ? PANEL_WIDTH_PX : 0);
    // The modes of a launch under a comms name are not those of one under none.
    if (this.#form !== null && this.fields.length > 0 && this.#identity !== this.#identityAsked) {
      void this.#readForm(this.harness);
    }
    // The name follows what it is rendered for, while the title or the panel shows it.
    if ((this.#titled || this.panel) && this.fields.length > 0) {
      const query = nameQuery(this.#nameContext, this.draft);
      if (query !== this.#nameKey) this.#readName(query);
    } else {
      this.#nameKey = null;
      this.#draftWaits = false;
    }
    this.#keepClock();
    // The names line follows the project and the name the sheet holds now, saved or not.
    const namesAt = this.sheet !== null && this.#withProjects ? namesPath(this.sheet) : null;
    if (namesAt !== this.#sheetNamesPath) {
      this.#sheetNamesPath = namesAt;
      if (namesAt === null) {
        this.#sheetNamesAsked += 1;
        this.sheetNamesRead = null;
      } else {
        void this.#readSheetNames(namesAt);
      }
    }
  }

  /** The comms name the form holds now; "" for none. */
  get #identity(): string {
    return valueOf(this.fields, this.set, "identity");
  }

  /** The launch target of the place the button launches in now; "" until targets are read. */
  get #target(): string {
    return this.targets === null ? "" : runOf(this.targets, this.picked, this.#cloudWhy).target;
  }

  /** The command mode of the place the button launches in now, by the form's last read;
   * undefined until the places a launch may run in are read, and for Cloud, which composes
   * no command, so nothing set is let go of while it is picked. */
  get #mode(): Mode {
    if (this.targets === null || this.#form === null) return undefined;
    return modeOf(this.#form.modes, this.#target);
  }

  /** The row values the harness's mode fixes for the launch target now. */
  get #fixed(): PresetValue[] {
    if (this.#form === null || this.#target === "") return [];
    return fixedOf(this.#form.modes, this.#target);
  }

  /** The fixed values active for the launch target now, excluding any row where an applied
   * preset sets another value. */
  get #lockedFixed(): PresetValue[] {
    const fields = this.fields as PanelField[];
    return this.#fixed.filter((item) => {
      const field = fields.find((row) => row.name === item.name);
      return field !== undefined && !fixedConflict(field, this.#form, item);
    });
  }

  /** Tells Home how wide the panel beside its column is now; 0 is no panel. */
  #side(width: number): void {
    this.dispatchEvent(new CustomEvent(SIDE_EVENT, { bubbles: true, composed: true, detail: { width } }));
  }

  protected firstUpdated(): void {
    let focused = document.activeElement;
    while (focused?.shadowRoot?.activeElement) focused = focused.shadowRoot.activeElement;
    // At a narrow width the shell returns focus to Pages when its Home link closes the band.
    if (focused === null || focused === document.body || focused.id === "moxi-pages-button"
        || (focused instanceof HTMLAnchorElement && focused.href === location.href)) {
      this.#box()?.focus();
    }
    this.#intoView();
  }

  /** Brings the box into view when an address opened it. */
  #intoView(): void {
    if (this.#address !== null) this.scrollIntoView({ block: "nearest" });
  }

  /** On a name address whose name is a seat's identity, opens that seat, with its preset
   * and its place, as a pick of it in the palette does. On the name of a seat that sets no
   * identity, opens that seat the same way, and the name still fills the comms name. Any
   * other name stays a bare name. */
  #openNamedSeat(): void {
    if (this.#address?.state !== "name" || this.#nameChecked || this.#nameLeft) return;
    this.#nameChecked = true;
    const named = seatOfName(this.presets, this.#address.id);
    const seat = named ?? unnamedSeatOf(this.presets, this.#address.id);
    if (named === null) this.#addressName = this.#address.id;
    if (seat !== null) {
      this.#nameSeat = named !== null;
      const place = presetPlace(seat, this.#withProjects);
      if (place !== null) this.pick = place;
      this.#apply({ kind: "seat", name: seat.name });
    }
    this.requestUpdate();
  }

  /**
   * Follows a seat or project preset address once the presets and the places are read: puts
   * that preset and its place on, as a pick in its palette does, and once only. A seat that
   * sets no identity fills its own name as the comms name, and a project preset address's
   * name after its `:` fills the comms name. A preset that is not there, or presets that
   * could not be read, say so in the box and apply nothing; once a later read can say, the
   * address is followed then, unless the user has picked a preset or a place meanwhile.
   */
  #followAddress(): void {
    const address = this.#address;
    if (address === null || (address.state !== "seat" && address.state !== "preset")) return;
    if (this.#followed || !this.#placed) return;
    if (this.#touched) {
      this.#followed = true;
      this.#addressNote = null;
      return;
    }
    if (this.#presetsWhy !== null || !this.#presetsRead) {
      this.#addressNote = unreadWords(this.#presetsWhy ?? "they have not been read yet");
      return;
    }
    this.#followed = true;
    const kind = address.state === "seat" ? "seat" : "project";
    const preset = this.#presetOf({ kind, name: address.id });
    if (preset === null) {
      this.#addressNote = missingWords(kind, address.id);
      return;
    }
    this.#addressNote = null;
    if (kind === "seat" && seatIdentity(preset) === null) this.#addressName = preset.name;
    if (kind === "project" && address.name !== undefined) this.#addressName = address.name;
    this.#putPreset({ kind, name: preset.name });
  }

  /**
   * Opens the side sheet a sheet address names, once both the presets and the catalog have
   * answered, and once only: the sheet's rows are built from the catalog, so without it the
   * sheet would stay empty. The box beside it applies no preset. What the address names
   * that is not there or can't be opened, and presets that could not be read, say so in the
   * box; a later read that can say follows it then, unless the user picked something
   * meanwhile or opened a sheet or Options.
   */
  #followSheet(): void {
    const address = this.#address;
    if (!isSheetAddress(address) || address === null || this.#followed) return;
    if (this.#touched || this.panel || this.menu !== "" || this.sheet !== null || this.childSheet !== null) {
      this.#followed = true;
      this.#addressNote = null;
      return;
    }
    if (this.#presetsWhy !== null || !this.#presetsRead) {
      if (this.#presetsWhy !== null) this.#addressNote = unreadWords(this.#presetsWhy);
      return;
    }
    if (this.#catalog === null || this.#catalog.state !== "up") return;
    const open = sheetOf(address, this.presets, this.childPresets);
    if (open === null) return;
    this.#followed = true;
    this.#addressNote = open.open === "none" ? open.note : null;
    if (open.open === "edit") this.#editPreset({ kind: open.kind, name: open.name });
    else if (open.open === "new") this.#newPreset("project");
    else if (open.open === "child") this.#openChildSheet(openChild(open.summary, open.mode));
    else if (open.open === "new-child") this.#openChildSheet(openNewChild());
    this.requestUpdate();
  }

  /** Sets the name address's comms name once the form draws that row, and once only, so an
   * edit of it stands; not before the presets say the name is no seat's, and not on a
   * seat whose preset gives the name. */
  #holdName(): void {
    const name = this.#addressName;
    if (name === null || this.#nameHeld || !this.#currentForm) return;
    const fields = this.fields as PanelField[];
    const field = fields.find((row) => row.name === "identity");
    if (field === undefined) return;
    this.#nameHeld = true;
    this.#edited("identity");
    this.options = withOption(this.options, field, name, fields);
    this.#nameFromAddress = Object.hasOwn(this.options, "identity");
  }

  #box(): HTMLTextAreaElement | null {
    return this.renderRoot.querySelector("textarea");
  }

  /** Why Cloud can't be picked now, as its row says it; null when it can. */
  get #cloudWhy(): string | null {
    return cloudDim(this.pick, this.briefFile);
  }

  /** Whether the button is set to Cloud now: the parts a cloud session takes nothing from
   * are off or hidden. */
  get #cloud(): boolean {
    return this.targets !== null && runOf(this.targets, this.picked, this.#cloudWhy).target === "cloud";
  }

  /** The read the Notes line makes now: its place, while Cloud is picked, cloud takes a notes
   * pick, and a project or a folder is on the line; null while there is no line. */
  get #notesAt(): string | null {
    return this.#cloud && this.targets?.cloudNotes === true ? notesQuery(this.pick) : null;
  }

  /** Whether the Notes line is shown and its choices for the place are still being read. */
  get #notesReading(): boolean {
    return this.#notesAt !== null && this.notesRead === undefined;
  }

  /** What a press sends of the notes: nothing unless the line shows choices it has read. */
  get #notesSent(): NotesSent {
    const read = this.#notesAt === null ? null : this.notesRead;
    return read === null || read === undefined || !read.offered ? {} : notesSent(read, this.notesPicks);
  }

  /** Reads the notes choices for the place `at`, the latest read's answer alone drawn; null
   * hides the line and holds the picks. A move to another place picks the own row again,
   * and an answer lets go of each held name it doesn't list pickable. */
  #readNotes(at: string | null): void {
    const asked = (this.#notesAsked += 1);
    this.#notesQuery = at;
    if (at === null) {
      if (this.menu === "notes") this.menu = "";
      return;
    }
    if (this.#notesPlace !== null && at !== this.#notesPlace) this.notesPicks = notesMoved(this.notesPicks);
    this.#notesPlace = at;
    this.notesRead = undefined;
    void api("launcher", `api/cloud-notes?${at}`).then((answer) => {
      if (asked !== this.#notesAsked) return;
      const read = parseNotesChoices(answer);
      this.notesRead = read;
      if (read !== null) this.notesPicks = notesKept(read, this.notesPicks);
    });
  }

  /** Whether a launch has all it needs from this piece: a place. */
  get ready(): boolean {
    return this.pick !== null && placed(this.pick);
  }

  /** The harness the form is drawn for; "" until `/api/form` has answered. */
  get harness(): string {
    return this.#form?.harness ?? "";
  }

  /** The rows this piece sets, over what `/api/form` fills: the brief, a brief file, a handoff, the place, the
   * model and the effort once the chip's menu set them, each value set in the panel, and
   * under those the values filled from the last launch. */
  get set(): Record<string, FormValue> {
    return { ...this.#fill, ...this.options, ...this.chosen,
             brief: this.brief === "" ? null : this.brief,
             ...(this.briefFile === "" ? {} : { brief_file: this.briefFile }),
             ...(this.handoff === null ? {} : { handoff: this.handoff }),
             ...(this.pick === null ? {} : pickValues(this.pick, this.#slug)) };
  }

  /** The filled values a launch in the button's place takes now. */
  get #fill(): Record<string, FormValue> {
    const fixedNames = new Set(this.#lockedFixed.map((item) => item.name));
    return fillIn(this.filled, this.fields as PanelField[], this.#mode, fixedNames);
  }

  /** Each panel row's value now: the one set in the panel, else the one filled, else the
   * form's fill. */
  get #values(): Record<string, FormValue> {
    return { ...this.#fill, ...this.options };
  }

  /** Each panel row's displayed value now, including values fixed by the launch target. */
  get #panelValues(): Record<string, FormValue> {
    const out: Record<string, FormValue> = { ...this.#values };
    const fields = this.fields as PanelField[];
    for (const item of this.#lockedFixed) {
      const field = fields.find((row) => row.name === item.name);
      if (field !== undefined) out[item.name] = fixedFormValue(field, item);
    }
    return out;
  }

  async #readCatalog(): Promise<void> {
    const mine = this.#opened;
    const answer = await api("launcher", "api/catalog");
    if (mine !== this.#opened) return;
    this.#catalog = answer.status === 200 ? parseCatalog(answer.data) : null;
    if (this.#catalog === null || this.#catalog.state === "error") this.unread = unreadWhy(answer, this.#catalog);
    this.#refill();    this.#followSheet();
  }

  /** Reads `/api/form` for the applied preset, for `harness` when one is asked, and with a
   * preset applied reads it again with none for the same harness. An answer that can't be
   * read leaves the form as it was. A read the fill asks for (`fill`) takes no form that is
   * refused; another harness read for any other reason lets go of the filled values, which
   * are the first harness's own. A harness the user picked (`picked`) then fills the comms
   * identity the last launch gives it, unless the user set the identity here. */
  async #readForm(harness: string, fill = false, picked = false): Promise<void> {
    const asked = (this.#asked += 1);
    this.#formIn = true;
    try {
      await this.#formRead(asked, harness, fill, picked);
    } finally {
      // The fill waits for the latest read of the form, however it ended.
      if (asked === this.#asked) {
        this.#formIn = false;
        this.#settle();
        if (this.#onAddressPreset) this.requestUpdate();
      }
    }
  }

  async #formRead(asked: number, harness: string, fill: boolean, picked: boolean): Promise<void> {
    const identity = this.fields.length === 0 ? "" : this.#identity;
    this.#identityAsked = identity;
    const choice = this.preset;
    const reads = async (path: string): Promise<Form | null> => {
      const answer = await api("launcher", path);
      const form = answer.status === 200 ? parseForm(answer.data) : null;
      if (form !== null && form.state !== "error") return form;
      if (asked === this.#asked && (this.#form === null || !sameChoice(this.#formChoice, choice))) {
        this.unread = unreadWhy(answer, form);
      }
      return null;
    };
    const form = await reads(formPath(choice, harness, identity));
    if (asked !== this.#asked) return;
    const base = form === null || choice.kind === "" ? null : await reads(formPath(NO_PRESET, form.harness, identity));
    if (asked !== this.#asked) return;
    if (form === null || (choice.kind !== "" && base === null) || (fill && form.refused !== null)) {
      if (fill) this.#filledNothing();
      return;
    }
    const other = this.#form !== null && form.harness !== this.#form.harness;
    if (other) this.chosen = {};
    if (other && !fill) this.filled = {};
    this.#form = form;
    this.#formChoice = choice;
    this.#base = base;
    this.#refill();
    void this.#readSignins();
    // A row the other harness has no place for in the panel is no longer set.
    if (other && this.fields.length > 0) {
      this.options = keptOptions(this.options, this.fields);
      this.pending = null;
    }
    if (other && picked && this.last !== null && this.fields.length > 0) {
      this.filled = pickedHarnessFill(lastFor(this.last, choice.kind), this.fields as PanelField[], form, this.#held());
    }
  }

  /** Reads the catalog and the form again, whichever the last read of it left unread. */
  #readUnread(): void {
    if (this.#catalog === null || this.#catalog.state === "error") void this.#readCatalog();
    if (this.#form === null || !sameChoice(this.#formChoice, this.preset)) void this.#readForm(this.harness);
    if (!this.#presetsRead || (this.#presetsWhy !== null && !this.#followed)) void this.#readPresets();
  }

  /** Builds the rows, `fields` and `baseFields`, from the catalog and the form, as the
   * catalog answers for the harness and the launch target the button has now; for every
   * target some row is taken on while that target is not read yet. */
  #refill(): void {
    if (this.#form === null) return;
    if (this.#catalog?.state === "up" && this.#currentForm) {
      this.unread = this.#catalog.harnesses.some(({ name }) => name === this.harness)
        ? "" : `the catalog has no form for ${harnessName(this.harness)}`;
    }
    const target = this.#target;
    this.#rowsFor = target;
    const on = target === "" ? undefined : target;
    this.fields = filledFields(fieldsFor(this.#catalog, this.#form.harness, on), this.#form, this.#formChoice);
    this.baseFields = this.#base === null ? this.fields
      : filledFields(fieldsFor(this.#catalog, this.#base.harness, on), this.#base, NO_PRESET);
    this.#settle();
  }

  // --- the fill from the last launch -----------------------------------------------------------

  /** Reads the last launch of what the line names now, `query`, and lets go of what was filled
   * from another; null names nothing to read. Only the latest read's answer fills. */
  #readLast(query: string | null): void {
    const asked = (this.#lastAsked += 1);
    this.#lastQuery = query;
    this.#lineFilled = false;
    // A resume address's box is the brief, and an earlier launch's address sends that
    // launch's own request, so nothing fills from the last launch.
    if (this.#onPast) {
      this.filled = {};
      this.last = null;
      this.#waiting = null;
      this.#fillHarness = "";
      this.#lastRead = true;
      return;
    }
    // A harness the last key's launch gave goes with it: the layers' is read again.
    if (Object.hasOwn(this.filled, HARNESS_ROW)) void this.#readForm("");
    this.filled = {};
    this.last = null;
    this.#waiting = null;
    this.#fillHarness = "";
    this.#lastRead = query === null;
    if (query === null) return;
    const key = lastKey(query) as LastKey;
    const lead = this.#leadFor(query);
    void api("launcher", `api/last?${query}`).then((answer) => {
      if (asked !== this.#lastAsked) return;
      const read = answer.status === 200 ? parseLast(answer.data) : null;
      this.#lastRead = true;
      if (read !== null && read.state === "up" && fills(read)) {
        this.#waiting = { ...(lead === null ? read : leadFirst(read, lead)), key };
      }
      this.#settle();
      this.requestUpdate();
    });
  }

  /** Fills from the last launch waiting, once the form for the applied preset is read; else
   * keeps of the filled values those the form still leaves at their shipped defaults. */
  #settle(): void {
    const form = this.#form;
    if (this.#formIn || form === null || this.fields.length === 0 || !sameChoice(this.#formChoice, this.preset)) return;
    const last = this.#waiting;
    if (last === null) {
      const kept = keptFill(this.filled, this.fields as PanelField[], form, this.preset.kind);
      if (Object.keys(kept).length !== Object.keys(this.filled).length) this.filled = kept;
      return;
    }
    const effective = lastFor(last, this.preset.kind);
    const step = harnessStep(effective, form);
    if (step === "read" && this.#fillHarness !== last.harness) {
      this.#fillHarness = last.harness as string;
      void this.#readForm(this.#fillHarness, true);
      return;
    }
    // Off the launch's harness only the comms identity for the form's own harness fills.
    const values = fillOf(effective, this.fields as PanelField[], form, this.#held());
    if (step !== "same" && Object.keys(values).length === 0) {
      this.#filledNothing();
      return;
    }
    this.filled = this.#fillHarness === form.harness ? { [HARNESS_ROW]: form.harness, ...values } : values;
    this.last = last;
    this.#waiting = null;
    this.#fillHarness = "";
    this.#lineFilled = true;
    this.#applyLineSeat();
  }

  /** Applies the seat whose comms name the project on the line has filled (`lineSeat`),
   * once the fill and the presets read for that pick have answered. The line stays on
   * the project. The box beside a sheet address applies none. */
  #applyLineSeat(): void {
    if (!this.#lineFilled || this.#presetsAnswered < this.#linePresetsAsked) return;
    this.#lineFilled = false;
    if (isSheetAddress(this.#address) || this.pick?.kind !== "project") return;
    const seat = lineSeat(this.presets, this.preset, this.pick, this.filled, this.#lineOff);
    if (seat === null) return;
    const key = this.pick.key;
    this.#apply({ kind: "seat", name: seat.name });
    this.#lineKey = key;
    this.requestUpdate();
  }

  /** The rows the user set here, which nothing fills over. */
  #held(): Set<string> {
    const held = new Set([...Object.keys(this.options), ...Object.keys(this.chosen), this.pending?.name ?? ""]);
    if (this.#nameLeft) return held;
    if ((this.#address?.state === "name" && !this.#nameSeat) || this.#addressName !== null) held.add("identity");
    return held;
  }

  /** The last launch waiting fills nothing; its comms identities stay for a harness picked
   * by hand. */
  #filledNothing(): void {
    this.last = keptForPick(this.#waiting);
    this.#waiting = null;
    this.#fillHarness = "";
    this.requestUpdate();
  }

  /** `Clear` on a filled value: the row is back at what the form is filled with. The harness
   * takes every filled value with it, and the form is read again for the layers' harness. */
  #clear(name: string): void {
    if (name === HARNESS_ROW) {
      this.filled = {};
      void this.#readForm("");
    } else {
      this.filled = withoutFill(this.filled, name);
    }
    if (Object.keys(this.filled).length > 0 || this.panel) return;
    void this.updateComplete.then(() => this.#box()?.focus());
  }

  /** A filled row the user edits is the user's change from now on, no longer filled. */
  #edited(...names: string[]): void {
    if (names.includes("identity")) this.#nameFromAddress = false;
    if (names.some((name) => Object.hasOwn(this.filled, name))) this.filled = withoutFill(this.filled, ...names);
  }

  /** Reads the presets and their problems. An older answer cannot replace a newer one,
   * and a read that fails leaves the presets read before. */
  async #readPresets(): Promise<void> {
    const mine = this.#opened;
    const asked = (this.#presetsAsked += 1);
    const answer = await api("launcher", "api/presets");
    const read = answer.status === 200 ? parsePresets(answer.data) : null;
    if (mine !== this.#opened || asked < this.#presetsAnswered) return;
    this.#presetsWhy = presetsWhy(answer.status, read);
    this.#presetsAnswered = asked;
    if (read !== null && read.state === "up") {
      this.#presetsRead = true;
      this.presets = read.presets;
      this.problems = read.problems;
      this.childPresets = read.children ?? [];
      this.defaultChildren = read.defaultChildren ?? [];
    }
    this.#applyLineSeat();
    this.#followAddress();
    this.#followSheet();
    this.requestUpdate();
  }

  /** Reads the launches running now; only the latest read's answer is taken. */
  async #readRunning(): Promise<void> {
    const asked = (this.#runningAsked += 1);
    const answer = await api("launcher", "api/running");
    if (asked === this.#runningAsked && answer.status === 200) this.#takeRunning(answer.data);
  }

  /** Reads `/api/agent-names`; only the latest read's answer is taken. One that fails, or
   * that is not up, drops what the last one gave, so no stale name is drawn. */
  async #readAgentNames(): Promise<void> {
    const asked = (this.#agentNamesAsked += 1);
    const answer = await api("launcher", "api/agent-names");
    if (asked !== this.#agentNamesAsked) return;
    const read = answer.status === 200 ? parseAgentNames(answer.data) : null;
    this.agentNames = read !== null && read.state === "up" ? read : null;
    void this.#readHeldPlaces();
  }

  /** Reads comms' roster for a card's name or for seats that comms says are held, while
   * comms and sessions are both installed. Only the latest answer is taken. */
  async #readHeldPlaces(): Promise<void> {
    const asked = (this.#heldAsked += 1);
    const names = this.agentNames;
    const seatHeld = namesShown(names) && names.checked && names.seats.some((item) => item.state === RUNNING);
    const wanted = installed("comms") && installed("sessions") && (this.#cardRosterName !== "" || seatHeld);
    if (!wanted) {
      this.heldPlaces = NO_HELD_PLACES;
      return;
    }
    const answer = await api("comms", "api/roster");
    if (asked !== this.#heldAsked) return;
    this.heldPlaces = answer.status === 200 ? parseHeldPlaces(answer.data) : NO_HELD_PLACES;
  }

  /** Reads the names of the sheet's project preset as the sheet has it; only the latest
   * read's answer is taken. */
  async #readSheetNames(path: string): Promise<void> {
    const asked = (this.#sheetNamesAsked += 1);
    const answer = await api("launcher", path);
    if (asked !== this.#sheetNamesAsked) return;
    this.sheetNamesRead = answer.status === 200 ? parseSheetNames(path, answer.data) : null;
  }

  /** Takes a value of `/api/running` or of the topic `running`. One that can't be read, or
   * that is not up, leaves what was read before. */
  #takeRunning(data: unknown): void {
    const value = parseRunning(data);
    if (value !== null && value.state === "up") {
      this.running = value.sessions;
      void this.#readAgentNames();
      this.#sheetNamesPath = null;
    }
    this.#runningChanged();
  }

  /** On a resume address, reads the session again when a launch running now starts or
   * stops holding it, since that is when it may become one launcher can't resume, or can
   * again. */
  #runningChanged(): void {
    if (this.#address?.state !== "resume" || !this.#resumeRead) return;
    const id = this.#address.id;
    const held = this.running.some((entry) => entry.session_id === id);
    const before = this.#resumeRunning;
    this.#resumeRunning = held;
    if (before !== null && before !== held) void this.#readResume();
  }

  /** The listed preset `choice` names, if any. */
  #presetOf(choice: Choice): Preset | null {
    return this.presets.find((preset) => preset.kind === choice.kind && preset.name === choice.name) ?? null;
  }

  /** Applies a preset, or none, and reads the form for it. The chip's choices go, since the
   * preset gives the model and the effort, and so does a cleared handoff, so the preset's or
   * the defaults' shows; values set in the panel stay. */
  #apply(choice: Choice): void {
    if (sameChoice(choice, this.preset)) return;
    this.#lineKey = null;
    const wasProject = this.preset.kind === "project";
    this.preset = choice;
    this.relabel = null;
    this.leftOut = [];
    this.chosen = {};
    this.handoff = handoffAtPreset(this.handoff);
    this.pending = null;
    if (choice.kind === "project") {
      this.filled = withoutFill(this.filled, ...IDENTITY_ROWS);
      void this.#readAgentNames();
    } else if (wasProject && this.#lastQuery) {
      this.#readLast(this.#lastQuery);
    }
    void this.#readForm(this.#presetOf(choice)?.harness ? "" : this.harness);
  }

  /** Reads the places and sets the line, once for each time the piece is connected. */
  async #open(): Promise<void> {
    const mine = (this.#opened += 1);
    const seen = this.#addedSeen;
    this.#linePresetsAsked = this.#presetsAsked + 1;
    const [where] = await Promise.all([openWhere(api, installed(PROJECTS)), this.#readPresets(), this.#readRunning(),
                                       this.#readAgentNames()]);
    if (mine !== this.#opened) return;
    this.#withProjects = where.withProjects;
    this.#openNamedSeat();
    this.#home = where.home;
    this.#actor = where.actor;
    this.places = where.places;
    if (where.read !== null) this.#take(where.read);
    this.#placed = true;
    // A project added while the places were read may not be among them.
    if (seen !== this.#addedSeen) void this.#readPlaces();
    this.#followAddress();
    // A name that is no seat's, held by an agent's project, starts in that project's folder.
    if (this.#address?.state === "name" && this.preset.kind === "" && this.pick === null) {
      this.pick = agentPlace(this.#known.listed, this.#address.id);
    }
    // A resume address sets its own place once that one session is read, and applies no
    // preset. A place the user picked while the read was under way stands, as does a
    // project address's place, set before this read. A project on the line can apply the
    // seat of the comms name it fills.
    if (this.#address?.state === "resume") {
      await this.#takeResume(mine);
      return;
    }
    if (this.#address?.state === "again") {
      await this.#takeAgain(mine);
      return;
    }
    if (this.pick !== null) return;
    this.pick = where.pick;
  }

  /** Reads the entry for the line at the top of an `again` box and the card for what will
   * run. If the targets are still out, their answer starts the card read. */
  async #takeAgain(mine: number): Promise<void> {
    this.#readAgainAtDefault();
    const id = this.#address?.id ?? "";
    const answer = await api("launcher", launchRead(id));
    if (mine !== this.#opened) return;
    const read = answer.status === 200 ? parsePasts(answer.data) : null;
    const found = read !== null && read.state === "up" ? read.sessions[0] ?? null : null;
    this.#againPast = found !== null && found.request_id === id ? found : null;
    this.#placeAgain();
    this.requestUpdate();
    void this.updateComplete.then(() => this.#intoView());
  }

  /** Puts the line above the box on where the earlier launch runs again, as `/api/recent`
   * says, else where it ran; once the places are read, so whether projects is there is known. */
  #placeAgain(): void {
    if (!this.#placed) return;
    const shows = this.againCard?.answer.shows ?? null;
    if (shows !== null) this.pick = resumePlace(shows, this.#withProjects);
    else if (this.#againPast !== null) this.pick = resumePlace(this.#againPast, this.#withProjects);
  }

  /** The address and the targets can arrive in either order. Read once for their default,
   * then again if the default changes. */
  #readAgainAtDefault(): void {
    if (this.#address?.state !== "again" || this.targets === null) return;
    if (this.#againFor === null || !sameDefault(this.#againFor, this.targets.default)) void this.#readAgain();
  }

  /** Reads `/api/recent` for the launch an `again` address names, with the button's default
   * now. Only the latest read's answer is drawn. A read for a box since left returns null,
   * as does a read with no targets listing. */
  async #readAgain(): Promise<Card | null> {
    const address = this.#address;
    if (this.targets === null || address?.state !== "again") return null;
    const id = address.id;
    const asked = (this.#againAsked += 1);
    const run = this.targets.default;
    this.#againFor = run;
    const at = Date.now();
    const answer = await api("launcher", `api/recent?${recentQuery(id, run)}`);
    if (!this.isConnected || this.#address !== address) return null;
    const why = answer.status === 0 ? "no answer from the shell"
      : `the launcher's page server answered ${answer.status}`;
    const card: Card = { id, answer: parseRecent(answer.status === 200 ? answer.data : null, why), run, at };
    if (asked !== this.#againAsked) return card;
    this.againCard = card;
    this.#placeAgain();
    return card;
  }

  /** A press of the button on an earlier launch's address: what the drawn answer says runs,
   * where its default places it, and nothing from the box. An answer older than
   * `CARD_FRESH_MS`, or read with another default, is read again first; one that differs from
   * what is drawn is drawn and not launched, so the next press runs what the box shows. */
  async #pressAgain(drawn: Card): Promise<void> {
    if (inFlight(this.flight) || this.targets === null || this.#again) return;
    const address = this.#address;
    this.#again = true;
    let held = drawn;
    try {
      await this.#readTargets();
      if (!this.isConnected || this.#address !== address) return;
      const run = (this.targets as Targets).default;
      if (Date.now() - held.at > CARD_FRESH_MS || !sameDefault(held.run, run)) {
        const read = await this.#readAgain();
        if (read === null || !sameDefault(drawn.run, read.run) || !sameAnswer(drawn.answer, read.answer)) return;
        held = read;
      }
    } finally {
      this.#again = false;
    }
    if (!this.isConnected || this.#address !== address || inFlight(this.flight) || held.answer.refused !== null
        || held.answer.resolution === undefined) return;
    const mine = (this.#pressed += 1);
    this.#stopFollow();
    this.#sent = null;
    this.#sentOn = {};
    this.#sentName = {};
    this.#sentFile = null;
    this.#sentHandoff = null;
    this.menu = "";
    this.flight = PRESSED;
    const body = { ...recentBody(held.answer.request), resolution: held.answer.resolution };
    await this.#send(mine, body, againRun(held.run, held.answer.request));
  }

  /** Reads the one past session a resume address names and puts the line on its place.
   * The button stays off until the read answers, and off when the session is not there
   * or cannot be resumed. Nothing is sent until the button is pressed. */
  async #takeResume(mine: number): Promise<void> {
    const past = await this.#readResume();
    if (mine !== this.#opened || past === undefined) return;
    if (past !== null) this.pick = resumePlace(past, this.#withProjects);
    void this.updateComplete.then(() => this.#intoView());
  }

  /** Reads the one past session a resume address names, keeps what it says, and returns it;
   * undefined when a later read was asked meanwhile. The place stays where it is. */
  async #readResume(): Promise<Past | null | undefined> {
    const id = this.#address?.state === "resume" ? this.#address.id : "";
    const asked = (this.#resumeAsked += 1);
    this.#resumeRead = false;
    const answer = await api("launcher", sessionRead(id));
    if (asked !== this.#resumeAsked) return undefined;
    const read = answer.status === 200 ? parsePasts(answer.data) : null;
    const found = read !== null && read.state === "up" ? read.sessions[0] ?? null : null;
    const past = found !== null && found.session_id === id ? found : null;
    this.#resume = past;
    this.#resumeRead = true;
    this.#resumeRunning = this.running.some((entry) => entry.session_id === id);
    this.requestUpdate();
    return past;
  }

  /** A press of the resume address's button: the session is resumed, and the button stays
   * off until the session is read again once the resume has ended, as the session is then
   * live or another launch's. */
  async #pressResume(past: Past): Promise<void> {
    this.#resumeRead = false;
    await this.#continue(past);
    if (!following(this.flight)) void this.#readResume();
  }

  #toggleChip(): void {
    this.menu = this.menu === "chip" ? "" : "chip";
    this.older = false;
  }

  /** Sets the model or the effort; an empty value is the row's empty state. */
  #setChip(name: string, value: string): void {
    this.#launchOnce = null;
    this.#edited(name);
    this.chosen = { ...this.chosen, [name]: value === "" ? null : value };
    this.older = false;
  }

  #setHarness(value: string): void {
    this.#launchOnce = null;
    this.older = false;
    if (value !== this.harness) void this.#readForm(value, false, true);
  }

  #openOlder(): void {
    this.older = true;
    void this.updateComplete.then(() => this.renderRoot.querySelector<HTMLInputElement>(".model .find")?.focus());
  }

  #olderKey(event: KeyboardEvent): void {
    if (event.key !== "Enter") return;
    event.preventDefault();
    const name = (event.target as HTMLInputElement).value.trim();
    if (name !== "") this.#setChip("model", name);
  }

  /** Opens the place menu with an empty find field that has the caret, each group cut, the
   * row in force active, and reads the places, the launches running now and the agents
   * again; or closes it. */
  #toggleWhere(): void {
    this.menu = this.menu === "where" ? "" : "where";
    if (this.menu !== "where") return;
    this.finding = "";
    this.whole = new Set();
    this.#typing = false;
    this.active = Math.max(0, oneOrder(this.#groups()).findIndex((row) => row.current));
    void this.#readPlaces();
    void this.#readRunning();
    void this.#readAgents();
    void this.updateComplete.then(() => this.renderRoot.querySelector<HTMLInputElement>(".placem .find")?.focus());
  }

  /** Reads `/api/agents` for the place menu; a failed read keeps no agent and says so. */
  async #readAgents(): Promise<void> {
    const mine = ++this.#agentsAsked;
    const answer = await api("launcher", "api/agents");
    if (mine !== this.#agentsAsked) return;
    const read = answer.status === 200 ? parseAgents(answer.data) : null;
    this.#agentsFailed = read === null;
    this.agents = read;
  }

  async #readPlaces(): Promise<void> {
    const mine = this.#opened;
    const answer = await api("launcher", "api/places");
    const read = answer.status === 200 ? parsePlaces(answer.data) : null;
    if (read === null || mine !== this.#opened) return;
    this.places = read.places;
    if (read.actor !== "") this.#actor = read.actor;
    this.#take(read);
  }

  /** Keeps what a places read lists of the projects rows and the inbox, each while the
   * shell lists its module too. */
  #take(read: Places): void {
    this.#known = { listed: this.#withProjects ? read.listed : null, inbox: installed(NOTES) ? read.inbox : null };
    this.#unread = read.unread;
    this.requestUpdate();
  }

  /** The slug a new inbox folder takes now, from the box's text. */
  get #slug(): string {
    return inboxSlug(this.brief, slugDate(times, Date.now() / 1000), (this.#known.inbox ?? []).map((one) => one.slug));
  }

  /** What the box has on that names an agent: the seat or project preset applied and the
   * comms name in force. */
  get #agentOn(): AgentOn {
    const name = this.fields.length === 0 ? "" : this.#identity;
    return { seat: this.preset.kind === "seat" ? this.preset.name : null,
             preset: this.preset.kind === "project" ? this.preset.name : null, name: name === "" ? null : name };
  }

  /** What the place menu sorts. */
  get #oneFacts(): OneFacts {
    return { places: this.places, listed: this.#known.listed, inbox: this.#known.inbox, running: this.running,
             scratch: takesScratch(this.fields), newInbox: takesInbox(this.fields), slug: this.#slug, home: this.#home,
             agents: this.agents, agentsFailed: this.#agentsFailed, problems: this.problems, on: this.#agentOn,
             unread: this.#unread, outside: this.#heldOutside };
  }

  /** The seats a session this launcher did not start holds, each with where sessions shows
   * that session, or null where comms' roster names none, as the seat palette reads them. */
  get #heldOutside(): Map<string, SessionPlace | null> {
    const out = new Map<string, SessionPlace | null>();
    for (const preset of this.presets) {
      if (preset.kind !== "seat") continue;
      const run = seatRun(preset, this.running, this.agentNames, this.heldPlaces);
      if (run.outside) out.set(preset.name, run.outsidePlace);
    }
    return out;
  }

  /** The groups the place menu draws for what is typed. */
  #groups(): GroupView[] {
    const facts = this.#oneFacts;
    const pick = this.pick ?? { kind: "choose" };
    return oneGroups(oneRows(facts, pick, times, Date.now() / 1000), facts, this.finding, this.whole, pick);
  }

  /** Takes a pick, with the preset it leaves applied, closes the menu and puts the caret
   * back in the box. Another place than the project a seat was taken off on lets a project
   * apply its seat again. */
  #choose(pick: Pick): void {
    this.#touched = true;
    this.#added = null;
    this.#launchOnce = null;
    this.relabel = null;
    this.pick = pick;
    this.menu = "";
    if (pick.kind !== "project" || pick.key !== this.#lineOff) this.#lineOff = null;
    this.#apply(afterPick(this.preset, pick, this.#lineKey));
    if (pick.kind === "project" && this.preset.kind === "" && pick.key !== this.#lineOff
        && !isSheetAddress(this.#address)) {
      // The same project keeps its fill, so look for its seat again without refilling.
      if (lastQuery(this.preset, pick) === this.#lastQuery && Object.hasOwn(this.filled, "identity")) {
        this.#lineFilled = true;
      }
      this.#linePresetsAsked = this.#presetsAsked + 1;
      void this.#readPresets();
    }
    void this.updateComplete.then(() => this.#box()?.focus());
  }

  /** Opens the palette of `kind`, closing any other menu, or closes it. Opened, its find field
   * is empty and has the caret, its active row is the applied preset's, and the presets and
   * the launches running now are read again. A palette takes the side sheet's place. */
  #togglePalette(kind: Kind): void {
    if (this.sheet !== null) this.#closeSheet(false);
    this.childSheet = null;
    const menu = kind === "project" ? "projects" : "seats";
    this.menu = this.menu === menu ? "" : menu;
    if (this.menu !== menu) return;
    this.finding = "";
    this.active = Math.max(0, this.#paletteRows(kind).findIndex((row) => row.current) + 1);
    void this.#readPresets();
    void this.#readRunning();
    void this.#readAgentNames();
    void this.updateComplete.then(() => this.renderRoot.querySelector<HTMLInputElement>(".pal .find")?.focus());
  }

  /** Applies a preset picked in a palette, or none, and moves the line to the place it names.
   * The one already applied, picked again, lets go of a cleared handoff too, and is from
   * then a seat picked by hand. A seat taken off on a project stays off there. */
  #pickPreset(choice: Choice): void {
    this.#touched = true;
    this.#added = null;
    this.menu = "";
    this.#launchOnce = null;
    if (this.preset.kind === "seat" && choice.kind === "") {
      this.#lineOff = this.pick?.kind === "project" ? this.pick.key : null;
    }
    this.#lineKey = null;
    this.#putPreset(choice);
    void this.updateComplete.then(() => this.#box()?.focus());
  }

  /** Applies a preset, or none, and moves the line to the place it names. */
  #putPreset(choice: Choice): void {
    this.handoff = handoffAtPreset(this.handoff);
    const preset = this.#presetOf(choice);
    const place = preset === null ? null : presetPlace(preset, this.#withProjects);
    if (place !== null) this.pick = place;
    this.#apply(choice);
  }

  /** Takes a row of the place menu: an agent's, as `#pickAgent` does, or a place; a row
   * that can't be picked does nothing. */
  #takeRow(row: OneRow): void {
    if (row.off) return;
    if (row.agent !== null) this.#pickAgent(row.agent);
    else if (row.pick !== null) this.#choose(row.pick);
  }

  /**
   * Puts an agent into the box, as All agents' Start would, and nothing is sent: a seat with
   * its place, as its palette's pick does; a project preset with its place, under the row's
   * name; the agent's own folder with its name; the newest launch under the name that can
   * run again, by the box's own address for it; else the name alone. Another agent's seat or
   * preset comes off.
   */
  #pickAgent(pick: AgentPick): void {
    if (pick.kind === "again") {
      this.menu = "";
      navigate("ui", boxRoute("again", pick.request));
      return;
    }
    this.#putAgent(pick);
    this.#menuAgent = pick.name;
    this.#openForPick(pick.name);
  }

  /** Opens Options after a pick of the agent `name` in the box's menu, where the window has
   * room for it beside Home's column, unless the user closed it on that agent's card; the
   * caret stays in the box. */
  #openForPick(name: string): void {
    if (this.#keptClosed !== null && this.#keptClosed === name) return;
    this.#keptClosed = null;
    if (typeof window === "undefined" || window.innerWidth < OPENS_BESIDE_PX || this.#onPast || this.#cloud) return;
    if (!this.panel) {
      const area = document.querySelector("#moxi-shell .moxi-page-area")?.getBoundingClientRect();
      const root = this.getRootNode();
      const desk = root instanceof ShadowRoot && root.host.matches("moxi-ui-home[desk]");
      // The right side's width comes out of the space Options itself takes. The page's
      // left edge moves with the left panel and its strip.
      const room = window.innerWidth - (area?.left ?? 0) - PANEL_WIDTH_PX;
      if (room < (desk ? DESK_CLEAR_PX : CLEAR_PX)) return;
      this.#closeSheet(false);
      this.childSheet = null;
      this.panel = true;
    }
    void this.updateComplete.then(() => this.#box()?.focus());
  }

  /** What `#pickAgent` puts into the box for `pick`. */
  #putAgent(pick: Exclude<AgentPick, { kind: "again" }>): void {
    this.#dropName();
    this.#nameLeft = false;
    this.#nameHeld = false;
    if (pick.kind === "seat") {
      const seat = this.#presetOf({ kind: "seat", name: pick.seat });
      if (seat !== null && seatIdentity(seat) === null) this.#addressName = pick.name;
      this.#pickPreset({ kind: "seat", name: pick.seat });
      return;
    }
    this.#addressName = pick.name;
    if (pick.kind === "preset") {
      this.#pickPreset({ kind: "project", name: pick.preset });
      return;
    }
    if (this.preset.kind !== "") this.#pickPreset(NO_PRESET);
    if (pick.kind === "own") this.#choose({ kind: "project", key: pick.key });
    else this.requestUpdate();
  }

  /** The keys in the place menu's find field: the up and down arrows move the active row
   * over every group; `Enter` picks it, or takes a typed folder path when no row is active;
   * `Shift+Enter` opens a running agent's session. Tab goes on to the next control. */
  #placeKey(event: KeyboardEvent, rows: readonly OneRow[]): void {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      this.active = moved(Math.min(this.active, rows.length - 1), event.key === "ArrowDown" ? 1 : -1, rows.length);
      void this.updateComplete.then(() => this.renderRoot.querySelector(".placem .prow.act")?.scrollIntoView({ block: "nearest" }));
      return;
    }
    if (event.key !== "Enter") return;
    event.preventDefault();
    const row = rows[Math.min(this.active, rows.length - 1)];
    if (row === undefined) {
      const path = typedFolder(this.finding);
      if (path !== null) this.#choose({ kind: "folder", path });
      return;
    }
    if (!event.shiftKey) this.#takeRow(row);
    else if (row.holder !== null) this.#openHolder(null, row.holder);
    else if (row.openAt !== null) this.#openAt(null, row.openAt);
  }

  #keys(event: KeyboardEvent): void {
    if (event.key !== "Escape" || (this.menu === "" && !this.titleOpen && !this.panel && this.sheet === null
                                   && this.childSheet === null)) return;
    event.stopPropagation();
    if (this.childSheet !== null) {
      this.#closeChildSheet();
      return;
    }
    if (this.sheet !== null) {
      this.#closeSheet();
      return;
    }
    if (this.menu === "" && this.titleOpen) {
      this.#closeTitle(true);
      return;
    }
    if (this.menu === "") {
      this.#closePanel();
      return;
    }
    const cardModel = this.menu === "chip" && this.panel
      ? this.renderRoot.querySelector<HTMLElement>('[data-card-row="model"]') : null;
    const face = cardModel ?? this.renderRoot.querySelector<HTMLElement>(".anchor.open > button");
    this.menu = "";
    face?.focus();
  }

  render() {
    return html`<div class="piece" data-box=${this.#address === null ? nothing : this.#address.state} @keydown=${this.#keys}>
      ${this.#above()}
      <div class="box">
        ${this.#pastLine()}
        ${this.#addressLine()}
        ${this.#title()}
        <textarea aria-label="What should the agent do?" placeholder="What should the agent do?"
          .value=${this.brief} ?disabled=${this.briefFile !== "" || this.#onAgain}
          @input=${(event: Event) => this.#edit((event.target as HTMLTextAreaElement).value)}></textarea>
        ${this.#againPart()}
        <div class="boxrow"><div class="left">${this.#plus()}${this.#chip()}${
          this.pick === null ? nothing : this.#where(this.pick)}${this.#permChip()}${this.#toolsChip()}${
          this.#optionsWord()}</div>${this.#button()}</div>
      </div>
      ${this.#resumeNote()}
      ${this.#onAgain ? nothing : this.#placeLine()}
      ${this.#onAgain ? nothing : this.#cloud ? html`${this.#notesLine()}<p class="cloudnote" data-line="cloud-note">${
        this.#notesAt === null ? CLOUD_NOTE : CLOUD_NOTES_NOTE}</p>` : html`
      ${this.#namesLine()}
      ${this.#seatLine()}
      ${this.#fileLine()}
      ${this.#handoffLine()}
      ${this.#changed()}
      ${this.#presetLine()}
      ${this.#briefLine()}`}
      ${this.#said()}
      ${this.#cloud ? nothing : html`${this.#previewPart()}${this.#recentLine()}`}
      ${this.panel ? this.#panel() : nothing}
      ${this.sheet ? this.#sheet() : nothing}
      ${this.childSheet ? this.#childSheetView() : nothing}
    </div>`;
  }

  /** The line above the box: the project preset's trigger, and at its right the seat
   * preset's and the child presets' triggers; not drawn while none is. */
  #above() {
    if (this.pick === null) return nothing;
    const project = this.#trigger("project");
    const seat = this.#trigger("seat");
    const kids = this.#childTrigger();
    if ([project, seat, kids].every((part) => part === nothing)) return nothing;
    return html`<div class="above">${project}<span class="grow"></span>${seat}${kids}</div>`;
  }

  /** The button in the box that says where the launch works, and the agent beside it, and
   * its menu while it is open. */
  #where(pick: Pick) {
    const word = whereFace(pick, this.#home, this.#known).word;
    const on = this.#agentOn;
    const agent = on.seat !== null || on.name !== null ? on.name ?? on.seat : null;
    const face = placeButton(pick, agent, this.#home, this.#known, this.#slug);
    const open = this.menu === "where";
    return html`<span class="where" data-word=${word}><span class=${open ? "anchor open" : "anchor"}><button type="button"
        class="face" aria-haspopup="true" aria-expanded=${open ? "true" : "false"} aria-label=${face.label}
        title=${face.title === "" ? nothing : face.title} ?disabled=${this.#onPast} @click=${this.#toggleWhere}><moxi-ui-icon
        name=${face.icon} aria-hidden="true"></moxi-ui-icon>${face.lead === "" ? nothing : html`<span class="lead">${
        face.lead}</span>`}<span>${this.#folder(face.dim, face.name)}</span><span class="v" aria-hidden="true">▾</span></button>${
        open ? this.#whereMenu(pick) : nothing}</span></span>`;
  }

  /** comms' refusal of the filled identity and the note of a live namesake in a project scope,
   * under the row `name` names when it is the identity; nothing when there is neither. */
  #refusedBeside(name: string) {
    if (name !== "identity" || this.last === null) return nothing;
    const harness = this.#form?.harness ?? "";
    const found = filledRefusal(this.last, this.#fill, harness);
    const note = filledNote(this.last, this.#fill, harness);
    return html`${found === null ? nothing : html`<p class="nref" data-refused=${found.code}>${refusalNote(found)}</p>`}${
      note === null ? nothing : html`<p class="nref" data-namesake>${note}.</p>`}`;
  }

  /** When the launch the fill came from was made; null for a default identity. */
  get #fillAt(): string | null {
    return this.last === null ? null : filledAt(this.last, this.#fill, this.#form?.harness ?? "");
  }

  /** When the launch the fill came from was made, as the page says it. */
  get #lastWhen(): string {
    return this.last === null ? "" : lastWhen(this.#fillAt ?? "", times, Date.now() / 1000);
  }

  /** The values filled from the last launch, as Options lists them; none while Cloud is
   * picked or no last launch is read. */
  get #fillList(): FillRow[] {
    if (this.#cloud || this.last === null) return [];
    return fillRows(this.#fill, this.fields as PanelField[], this.#home);
  }

  /** `From last launch` in Options, under the card or on top with none: each filled value
   * with its label, its value and `Clear`, comms' refusal beside a name, and where the values
   * came from; `Default` for the default filled with no launch. Nothing while none is. */
  #fillBlock() {
    const rows = this.#fillList;
    if (rows.length === 0 || this.last === null) return nothing;
    const from = this.#fillAt === null ? BY_DEFAULT : FROM_LAST;
    return html`<section class="fblock" role="region" aria-label=${from} data-block="fill"><h3>${from}</h3>
      ${rows.map((row) => html`<div class=${row.danger ? "fr dg" : "fr"} data-fill=${row.name}><span>${row.label}</span><span
        class="d">${row.text}</span><button type="button" aria-label=${`${CLEAR} ${row.label}`}
        @click=${() => this.#clear(row.name)}>${CLEAR}</button>${this.#refusedBeside(row.name)}</div>`)}
      <p class="fnote">${fillNote(this.last.key, this.#lastWhen, rows.length)}</p></section>`;
  }

  /** What is wrong in the presets file as a whole, on top of Options in the file's own words
   * with its hint; nothing while the file has no problem of its own. */
  #fileFaults() {
    const found = fileProblems(this.problems);
    if (found.length === 0) return nothing;
    return html`<div class="pfaults" data-panel-line="file">${found.map((problem) => html`<p class="fprob"
      data-problem=${problem.code}>${problem.problem}${problem.hint === "" ? nothing : html`<span class="hint">${
      problem.hint}</span>`}</p>`)}</div>`;
  }

  /** A preset trigger on the line, `Project preset <name>` or `Seat preset <name>`, and its
   * palette while it is open; nothing while no preset of its kind is listed or applied and
   * the presets file has no problem of its own to show. */
  #trigger(kind: Kind) {
    if (this.preset.kind !== kind && !this.presets.some((preset) => preset.kind === kind)
        && fileProblems(this.problems).length === 0) return nothing;
    const words = PALETTES[kind];
    const face = presetFace(this.preset, kind);
    const open = this.menu === (kind === "project" ? "projects" : "seats");
    return html`<span class=${kind === "seat" ? "trig seat" : "trig"} data-item=${`${kind}-preset`}><span
      class="k">${words.trigger}</span><span
      class=${open ? "anchor open" : "anchor"}><button type="button" class="pre" aria-haspopup="dialog"
        aria-expanded=${open ? "true" : "false"} aria-label=${`${words.trigger} ${face.name}`} ?disabled=${this.#onPast || this.#cloud}
        @click=${() => this.#togglePalette(kind)}>${face.dim ? html`<span class="p">${face.name}</span>` : face.name}<span
        class="v" aria-hidden="true">▾</span></button>${open ? this.#palette(kind) : nothing}</span></span>`;
  }

  /** The palette's rows for `kind`, in its order. */
  #paletteRows(kind: Kind): PaletteRow[] {
    const fieldsOf = (harness: string | null) => fieldsFor(this.#catalog, harness ?? this.harness) as PanelField[];
    return paletteRows(kind, { presets: this.presets, problems: this.problems, running: this.running,
                               names: this.agentNames, held: this.heldPlaces, applied: this.preset,
                               projects: this.#withProjects, home: this.#home, fieldsOf });
  }

  /** The rows the open palette draws: its `No ... preset` row (null) while nothing is typed,
   * then each preset find leaves. */
  #paletteItems(rows: readonly PaletteRow[]): (PaletteRow | null)[] {
    const shown = found(rows, this.finding);
    return this.finding.trim() === "" ? [null, ...shown] : shown;
  }

  #palette(kind: Kind) {
    const words = PALETTES[kind];
    const rows = this.#paletteRows(kind);
    const items = this.#paletteItems(rows);
    const active = Math.min(this.active, items.length - 1);
    const shown = items.filter((row) => row !== null).length;
    const heads = paletteHeads(kind, this.agentNames);
    return html`<div class=${`menu pal ${kind}${heads.length > 3 ? " names" : ""}`}
        data-menu=${kind === "project" ? "projects" : "seats"} role="dialog" aria-label=${words.title}>
      <div class="phd"><b>${words.title}</b><span class="psub">${paletteSub(kind, this.agentNames)}</span><button type="button" class="close"
        @click=${this.#closePalette}>${CLOSE}</button></div>
      <div class="findrow"><input class="find" type="text" role="combobox" aria-expanded="true" aria-controls="pal-list"
          aria-activedescendant=${active < 0 ? nothing : `pal-${active}`} aria-label=${words.find} placeholder=${words.find}
          autocomplete="off" spellcheck="false" .value=${this.finding}
          @input=${(event: Event) => { this.finding = (event.target as HTMLInputElement).value; this.active = 0; }}
          @keydown=${(event: KeyboardEvent) => this.#paletteKey(event, kind, items)}><span class="count" data-count>${
          paletteCount(kind, rows, shown, this.finding)}</span></div>
      <div class="colh" aria-hidden="true"><span></span>${heads.map((head) => html`<span>${head}</span>`)}${
        heads.length > 3 ? nothing : html`<span></span>`}<span></span></div>
      <div class="list" id="pal-list" role="listbox" aria-label=${words.title}>${
        items.map((row, at) => this.#paletteRow(kind, row, at, at === active))}</div>
      <div class="pfoot">${fileProblems(this.problems).map((problem) => html`<p class="fprob" data-problem=${problem.code}>${
        problem.problem}${problem.hint === "" ? nothing : html`<span class="hint">${problem.hint}</span>`}</p>`)}<button
        type="button" class="anew" data-act="new" @click=${() => this.#newPreset(kind)}>${words.create}</button><span
        class="keys">${words.keys.map(([key, does]) => html`<span><kbd>${key}</kbd>${does}</span>`)}</span></div>
    </div>`;
  }

  /** One row of a palette: `row` null is its `No ... preset` row. */
  #paletteRow(kind: Kind, row: PaletteRow | null, at: number, active: boolean) {
    const point = () => {
      if (this.active !== at) this.active = at;
    };
    if (row === null) {
      const current = this.preset.kind !== kind;
      return html`<div class=${active ? "pr nopre act" : "pr nopre"} id=${`pal-${at}`} role="option"
        aria-selected=${current ? "true" : "false"} data-preset="" data-current=${current ? "true" : "false"}
        @pointermove=${point} @click=${() => this.#pickNone(kind)}><span class="tick" aria-hidden="true">${
        current ? "✓" : ""}</span><span class="nm">${PALETTES[kind].none}</span></div>`;
    }
    const holder = row.holder;
    const outsidePlace = row.outsidePlace;
    const act = rowAct(row);
    return html`<div class=${active ? "pr act" : "pr"} id=${`pal-${at}`} role="option"
        aria-selected=${row.current ? "true" : "false"} data-preset=${choiceKey(row.choice)}
        data-current=${row.current ? "true" : "false"} data-running=${holder === null && !row.outside ? "false" : "true"}
        data-broken=${row.broken ? "true" : "false"} @pointermove=${point} @click=${() => this.#pickPreset(row.choice)}><span
        class="tick" aria-hidden="true">${row.current ? "✓" : ""}</span><span class="nm">${row.name}</span><span
        class="pj">${row.place}</span><span class="d"><span class="at">${row.place}${
        row.place !== "" && row.sets.length > 0 ? " · " : ""}</span>${row.sets.map((word, n) =>
        html`${n === 0 ? "" : " · "}<span class=${word.danger ? "dg" : ""}>${word.text}</span>`)}</span><span class="r">${
        row.broken ? html`<span class="fix">${NEEDS_FIX}</span>` : nothing}${holder === null && !row.outside ? nothing
        : html`<span class="run"><span class="dot" aria-hidden="true"></span>${RUNNING}</span>`}${row.next === null ? nothing
        : html`<span class="nx" data-next=${row.next}>${NEXT} <b>${row.next}</b></span>`}</span><span
        class="acts">${active ? html`<button type="button" class="tb" data-act="edit" aria-label=${`${EDIT} ${row.name}`}
          @click=${(event: Event) => { event.stopPropagation(); this.#editPreset(row.choice); }}>${EDIT}</button>` : nothing}${holder !== null
          ? html`<a class="tb" data-act="open" href=${hrefOf(this.#openPlace(holder))} aria-label=${`Open ${row.name}`}
              @click=${(event: MouseEvent) => { event.stopPropagation(); this.#openHolder(event, holder); }}>${OPEN}</a>`
          : outsidePlace !== null
          ? html`<a class="tb" data-act="open" href=${hrefOf(outsidePlace)} aria-label=${`Open ${row.name}`}
              @click=${(event: MouseEvent) => { event.stopPropagation(); this.#openAt(event, outsidePlace); }}>${OPEN}</a>`
          : act === null ? nothing
          : html`<button type="button" class="tb" data-act="launch" aria-label=${`Launch ${row.name}`}
              @click=${(event: Event) => { event.stopPropagation(); this.#launchRow(row.choice); }}>${act}</button>`
        }</span>${row.outside ? html`<span class="held" data-held>${HELD_OUTSIDE}</span>` : nothing}</div>`;
  }

  /** The keys in a palette's find field: the arrows move the active row, `Enter` picks it,
   * `Shift+Enter` launches it, or opens a running seat's session, and `e` edits the active
   * preset while the find field is empty. Any other `e` is typed. */
  #paletteKey(event: KeyboardEvent, kind: Kind, items: readonly (PaletteRow | null)[]): void {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      this.active = moved(Math.min(this.active, items.length - 1), event.key === "ArrowDown" ? 1 : -1, items.length);
      void this.updateComplete.then(() => this.renderRoot.querySelector(".pal .pr.act")?.scrollIntoView({ block: "nearest" }));
      return;
    }
    if (editsOnKey(event.key, this.finding, event.shiftKey, event.altKey, event.ctrlKey, event.metaKey)) {
      const row = items[Math.min(this.active, items.length - 1)];
      if (row) {
        event.preventDefault();
        this.#editPreset(row.choice);
      }
      return;
    }
    if (event.key !== "Enter") return;
    event.preventDefault();
    const row = items[Math.min(this.active, items.length - 1)];
    if (row === undefined) return;
    if (row === null) {
      if (!event.shiftKey) this.#pickNone(kind);
    } else if (!event.shiftKey) {
      this.#pickPreset(row.choice);
    } else if (row.holder !== null) {
      this.#openHolder(null, row.holder);
    } else if (row.outsidePlace !== null) {
      this.#openAt(null, row.outsidePlace);
    } else if (rowAct(row) !== null) {
      this.#launchRow(row.choice);
    }
  }

  /** `No project preset` or `No seat preset`: takes off the applied preset of that kind. */
  #pickNone(kind: Kind): void {
    if (this.preset.kind === kind) {
      this.#pickPreset(NO_PRESET);
      return;
    }
    this.menu = "";
    void this.updateComplete.then(() => this.#box()?.focus());
  }

  /** A row's `Launch`: picks the preset, and launches it now, or once the reads the pick
   * started end; one that can't launch then says why (`#launchPicked`). */
  #launchRow(choice: Choice): void {
    this.#pickPreset(choice);
    this.#launchOnce = choice;
    this.requestUpdate();
  }

  /** Where `Open` goes for a launch running now, as a session's name in Home's tool boxes
   * goes. */
  #openPlace(holder: RunningEntry): SessionPlace {
    return openPlace(holder, installed("sessions"));
  }

  /** Goes to a running launch's session; a click with a modifier key is the browser's. */
  #openHolder(event: MouseEvent | null, holder: RunningEntry): void {
    this.#openAt(event, this.#openPlace(holder));
  }

  /** Goes to `where`, closing a palette; a click with a modifier key is the browser's. */
  #openAt(event: MouseEvent | null, where: SessionPlace): void {
    if (event !== null && (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey)) return;
    event?.preventDefault();
    this.menu = "";
    go(where, { navigate, setAddress });
  }

  #closePalette = (): void => {
    const face = this.renderRoot.querySelector<HTMLElement>(".anchor.open > button");
    this.menu = "";
    face?.focus();
  };

  /** Opens the side sheet for a new preset of `kind`, in place of Options and the palette. */
  #newPreset(kind: Kind): void {
    this.menu = "";
    if (this.panel) {
      this.panel = false;
      this.query = "";
      this.draft = null;
      this.nameSaid = "";
    }
    this.childSheet = null;
    this.sheet = openNew(kind);
    this.#focusSheet();
    void this.#loadSheet();
  }

  /** Opens the side sheet on `choice`'s preset, in place of Options and the palette. */
  #editPreset(choice: Choice): void {
    const preset = this.#presetOf(choice);
    if (preset === null || (preset.kind !== "seat" && preset.kind !== "project")) return;
    this.menu = "";
    if (this.panel) {
      this.panel = false;
      this.query = "";
      this.draft = null;
      this.nameSaid = "";
    }
    this.childSheet = null;
    this.sheet = openSheet(preset);
    this.#focusSheet();
    void this.#loadSheet();
  };

  /** Closes the side sheet. With `focus`, the caret goes back to the box. */
  #closeSheet(focus = true): void {
    if (this.sheet === null) return;
    this.#sheetAsked += 1;
    this.sheet = null;
    if (focus) void this.updateComplete.then(() => this.#box()?.focus());
  }

  /** The line under the box while a seat is applied: `Seat ui-lead · running in slot 3 ·
   * Open`, or `Seat planner · not running`, with whether it starts from its standing
   * instructions. */
  #seatLine() {
    const seat = this.preset.kind === "seat" ? this.#presetOf(this.preset) : null;
    if (seat === null) return nothing;
    const line = seatLine(seat, this.running, this.agentNames, this.heldPlaces);
    const { holder, outsidePlace } = line;
    return html`<div class="changed" data-line="seat"><span><span class="k">${SEAT}</span> <b>${line.name}</b> · ${
      line.state}${holder !== null ? html` · <a href=${hrefOf(this.#openPlace(holder))} data-act="open"
        @click=${(event: MouseEvent) => this.#openHolder(event, holder)}>${OPEN}</a>`
        : line.tail === "" ? nothing : ` · ${line.tail}`}${outsidePlace === null ? nothing
        : html` · <a href=${hrefOf(outsidePlace)} data-act="open"
          @click=${(event: MouseEvent) => this.#openAt(event, outsidePlace)}>${OPEN}</a>`}</span></div>`;
  }

  /** The Names line under the box while a project preset is applied and the button names
   * the name its launch takes: `Names kestrel-lead running · kestrel-helper next · then
   * kestrel-worker-1`; nothing without names, and while the launch takes no sequence name
   * (an identity set in the panel, or a preview that filled none). */
  #namesLine() {
    const names = this.#buttonAgentName === null ? null : namesLine(this.agentNames, this.preset);
    if (names === null) return nothing;
    return html`<div class="changed names" data-line="names"><span><span class="k">${NAMES}</span> ${names.map((entry, n) => {
      const words = nameWords(entry);
      return html`${n === 0 ? "" : " · "}<span class="nw" data-name=${entry.name} data-state=${entry.state}>${
        words.before === "" ? "" : `${words.before} `}${entry.state === "next" ? html`<b>${entry.name}</b>` : entry.name}${
        words.after === "" ? "" : ` ${words.after}`}</span>`;
    })}</span></div>`;
  }

  /** The Notes line while Cloud is picked and its notes can be picked: the face naming the
   * notes picked, with its menu, or `reading…` while the choices are read, or what stands
   * in for the menu (a failed read, notes cloud can't give, a place cloud refuses). */
  #notesLine() {
    if (this.#notesAt === null) return nothing;
    const read = this.notesRead;
    if (read === null) return this.#notesSaid(NOTES_UNREAD, "unread");
    if (read !== undefined) {
      if (!read.offered) return nothing;
      if (read.placeRefused !== null) return this.#notesSaid(read.placeRefused, "refused");
      if (!read.available) return this.#notesSaid(read.reason, "unavailable");
    }
    const open = this.menu === "notes" && read !== undefined;
    const face = read === undefined ? NOTES_READING : notesFace(read, this.notesPicks);
    return html`<div class="changed notes" data-line="notes"><span><span class="k">${NOTES_WORD}</span><span
      class=${open ? "anchor open" : "anchor"}><button type="button" class="pre" aria-haspopup="true"
        aria-expanded=${open ? "true" : "false"} aria-label=${`${NOTES_WORD} ${face}`} data-face ?disabled=${read === undefined}
        @click=${() => { this.menu = open ? "" : "notes"; }}>${face}<span class="v" aria-hidden="true">▾</span></button>${
        open && read !== undefined ? this.#notesMenu(read) : nothing}</span></span></div>`;
  }

  /** The Notes line with words in place of its menu: a read that failed, notes cloud can't
   * give, or cloud's refusal of the place, the last in the problem tone. */
  #notesSaid(said: string, why: "unread" | "unavailable" | "refused") {
    return html`<div class="changed notes" data-line="notes"><span><span class="k">${NOTES_WORD}</span><span
      class=${why === "refused" ? "problem" : ""} data-said=${why}>${said}</span></span></div>`;
  }

  /** The Notes menu: a row per choice in cloud's order, each pickable one a check to click,
   * and each other dim with cloud's reason. */
  #notesMenu(read: NotesChoices) {
    return html`<div class="menu notesm" data-menu="notes" role="menu" aria-label=${NOTES_WORD}>${
      notesMenu(read, this.notesPicks).map((row) => {
        const inner = html`<span aria-hidden="true">${row.checked ? "✓" : ""}</span><span class="name">${row.label}</span><span
          class="d">${row.words}</span>`;
        if (row.dim) {
          return html`<div class="row taken" role="menuitemcheckbox" aria-checked="false" aria-disabled="true"
            data-notes=${row.name}>${inner}</div>`;
        }
        return html`<button type="button" class="row" role="menuitemcheckbox" aria-checked=${row.checked ? "true" : "false"}
          data-notes=${row.name} @click=${() => { this.notesPicks = notesToggled(this.notesPicks, row); }}>${inner}</button>`;
      })}</div>`;
  }

  /** The line under the box for the place picked: a new inbox folder's slug, following the
   * box, or an agent home a launch runs under now, with `Open`; absent for any other. */
  #placeLine() {
    const line = this.pick === null ? null : placeLine(this.pick, this.#known.listed, this.running);
    if (line === null) return nothing;
    const holder = line.holder;
    return html`<div class="changed" data-line="place"><span><span class="k">${line.word}</span>${
      line.name === "" ? nothing : html`<b>${line.name}</b> · `}${line.said}${holder === null ? nothing : html` · <a
        href=${hrefOf(this.#openPlace(holder))} data-act="open"
        @click=${(event: MouseEvent) => this.#openHolder(event, holder)}>${OPEN}</a>`}</span></div>`;
  }

  #folder(dim: string, name: string) {
    return html`${dim === "" ? nothing : html`<span class="p">${dim}</span>`}${name}`;
  }

  /** The place menu: the find field, then each group under its heading, cut with a row that
   * shows it whole, Agents ending with the link to All agents where the answer left older
   * names out, Neither with `Another folder`; the line a search with no match draws, and
   * the keys. */
  #whereMenu(_pick: Pick) {
    const groups = this.#groups();
    const rows = oneOrder(groups);
    const miss = oneMiss(groups, this.finding);
    const active = Math.min(this.active, rows.length - 1);
    const find = this.#typing ? TYPE_PATH : FIND_ONE;
    let at = 0;
    return html`<div class="menu placem" data-menu="where" role="dialog" aria-label=${MENU_TITLE}>
      <div class="mh"><b>${MENU_TITLE}</b><button type="button" class="tb close" @click=${this.#closePalette}>${CLOSE}</button></div>
      <div class="findrow"><input class="find" type="text" role="combobox" aria-expanded="true" aria-controls="place-list"
          aria-activedescendant=${active < 0 ? nothing : `place-${active}`} aria-label=${find}
          placeholder=${find} autocomplete="off" spellcheck="false" .value=${this.finding}
          @input=${(event: Event) => { this.finding = (event.target as HTMLInputElement).value; this.active = 0; }}
          @keydown=${(event: KeyboardEvent) => this.#placeKey(event, rows)}></div>
      <div class="list" id="place-list" role="listbox" aria-label=${MENU_TITLE}>${groups.map((view) => html`<div
          class="group" role="group" data-group=${view.group} aria-label=${GROUP_WORDS[view.group]}><div class="gh">${
          GROUP_WORDS[view.group]}</div>${view.rows.map((row) => {
            const mine = at;
            at += 1;
            return this.#placeRow(row, mine, mine === active);
          })}${view.more === 0 ? nothing : html`<button type="button" class="more" data-more=${view.group}
            @click=${() => this.#showWhole(view.group)}>${moreWords(view.group, view.more)}</button>`}${
          view.older ? html`<a class="more" data-older href=${`/m/ui/${ALL_ADDRESS}`}
            @click=${(event: MouseEvent) => this.#toAllAgents(event)}>${OLDER_AGENTS}</a>` : nothing}${
          view.group === "neither" && this.finding.trim() === "" ? html`<button type="button" class="more" data-another
            @click=${this.#anotherFolder}>${ANOTHER_FOLDER}</button>` : nothing}${
          view.empty === "" ? nothing : html`<p class="empty" data-empty>${view.empty}</p>`}${
          view.unread === "" ? nothing : html`<p class="empty" data-unread>${view.unread}</p>`}</div>`)}${
        miss === null ? nothing : html`<p class="empty" data-miss>${miss}</p>`}</div>
      <div class="pfoot"><span class="keys"><span><kbd>↑↓</kbd>move</span><span><kbd>↵</kbd>pick</span><span><kbd>shift ↵</kbd>open a
        running agent</span><span><kbd>esc</kbd>close</span></span></div>
    </div>`;
  }

  /** Shows a group of the place menu whole, past its cut. */
  #showWhole(group: Group): void {
    this.whole = new Set([...this.whole, group]);
    void this.updateComplete.then(() => this.renderRoot.querySelector<HTMLInputElement>(".placem .find")?.focus());
  }

  /** `Another folder`: the caret in the find field, which asks for a folder path. */
  #anotherFolder = (): void => {
    this.#typing = true;
    this.requestUpdate();
    void this.updateComplete.then(() => this.renderRoot.querySelector<HTMLInputElement>(".placem .find")?.focus());
  };

  /** Goes to All agents; a click with a modifier key is the browser's. */
  #toAllAgents(event: MouseEvent): void {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    this.menu = "";
    navigate("ui", ALL_ADDRESS);
  }

  /** One row of the place menu: the tick on the row in force, what it is (and for one of a
   * name's several presets, which), where, and when it was last used; a running agent says
   * `running`, with `Open` to this launcher's launch that holds it, or to the session one
   * that it did not start holds where comms' roster names it, and no `Open` where neither is
   * known; a row whose preset has an error says `needs a fix`, and one whose folder is gone
   * `folder missing` and can't be picked. */
  #placeRow(row: OneRow, at: number, active: boolean) {
    const holder = row.holder;
    const openAt = row.openAt;
    const classes = ["prow", row.detail === "" && row.which === "" ? "wide" : "", row.off ? "off" : "", active ? "act" : ""]
      .filter((one) => one !== "").join(" ");
    return html`<div class=${classes} id=${`place-${at}`} role="option"
        aria-selected=${row.current ? "true" : "false"} aria-disabled=${row.off ? "true" : nothing} data-place=${row.id}
        data-current=${row.current ? "true" : "false"} data-running=${row.running ? "true" : "false"}
        @pointermove=${() => { if (this.active !== at) this.active = at; }} @click=${() => this.#takeRow(row)}><span
        class="tick" aria-hidden="true">${row.current ? "✓" : ""}</span><span class="nm">${this.#folder(row.dim, row.name)}${
        row.which === "" ? nothing : html`<span class="which">${row.which}</span>`}</span><span
        class="d">${row.detail}${row.note === "" ? nothing : html`<span class="note">${row.note}</span>`}</span><span class="r">${
          row.running ? html`<span class="run"><span class="dot" aria-hidden="true"></span>${RUNNING}</span>` : row.time}</span><span
        class="acts">${holder !== null
          ? html`<a class="tb" data-act="open" href=${hrefOf(this.#openPlace(holder))} aria-label=${`Open ${row.name}`}
              @click=${(event: MouseEvent) => { event.stopPropagation(); this.#openHolder(event, holder); }}>${OPEN}</a>`
          : openAt !== null
          ? html`<a class="tb" data-act="open" href=${hrefOf(openAt)} aria-label=${`Open ${row.name}`}
              @click=${(event: MouseEvent) => { event.stopPropagation(); this.#openAt(event, openAt); }}>${OPEN}</a>`
          : nothing}</span></div>`;
  }

  #chip() {
    if (this.#onPast || this.fields.length === 0) return nothing;
    const chosen = { ...this.#fill, ...this.chosen };
    const model = valueOf(this.fields, chosen, "model");
    const effort = hasEffort(this.fields) ? valueOf(this.fields, chosen, "effort") : null;
    const open = this.menu === "chip";
    return html`<span class=${open ? "anchor open" : "anchor"}><button type="button" class="chip"
      aria-haspopup="true" aria-expanded=${open ? "true" : "false"} aria-label="Harness and model"
      ?disabled=${this.#cloud} @click=${this.#toggleChip}><moxi-ui-harness size="small" name=${this.harness}
        label=${harnessName(this.harness)} model=${model || nothing}></moxi-ui-harness>${chipFace(this.harness, model, effort)}<span class="v"
      aria-hidden="true">▾</span></button>${open ? this.#chipMenu(model, effort ?? "") : nothing}</span>`;
  }

  #chipMenu(model: string, effort: string) {
    const menu = chipMenu(this.fields, this.harness, model, effort);
    const list = (items: ChipItem[], pick: (value: string) => void, marked = false) => items.map((item) =>
      html`<button type="button" class="row" data-current=${item.current ? "true" : "false"}
        @click=${() => pick(item.value)}><span aria-hidden="true">${item.current ? "✓" : ""}</span>${marked
        ? html`<moxi-ui-harness size="small" name=${item.value} label=${item.label} aria-hidden="true"></moxi-ui-harness>`
        : nothing}<span class="name">${item.label}</span></button>`);
    return html`<div class="menu model" data-menu="chip">
      <div class="cols">
        <div data-list="harness"><div class="hd">Harness</div>${list(menu.harness, (value) => this.#setHarness(value), true)}</div>
        <div data-list="model"><div class="hd">Model</div>${list(menu.model, (value) => this.#setChip("model", value))}
          <button type="button" class="row d" data-current=${menu.typed === "" ? "false" : "true"}
            @click=${this.#openOlder}><span aria-hidden="true">${menu.typed === "" ? "" : "✓"}</span><span
            class="name">older…</span></button></div>
        ${menu.effort === null ? nothing : html`<div data-list="effort"><div class="hd">Effort</div>${
          list(menu.effort, (value) => this.#setChip("effort", value))}</div>`}
      </div>
      ${this.older ? html`<input class="find" type="text" aria-label="A model's full name"
        placeholder="A model's full name" autocomplete="off" spellcheck="false" .value=${menu.typed}
        @keydown=${this.#olderKey}>` : nothing}
    </div>`;
  }

  // --- the Permissions and Tools chips ---------------------------------------------------------

  /** What the Tools chip says now; null where it is not drawn. */
  get #toolsWords(): ToolsWords | null {
    if (this.fields.length === 0 || this.#onPast) return null;
    return toolsWords(this.harness, this.fields as PanelField[], this.#panelValues, this.#mode);
  }

  /** What the Permissions chip says now; null where it is not drawn, as while a tool limit
   * composes the permission mode. */
  get #permWords(): PermWords | null {
    if (this.fields.length === 0 || this.#onPast) return null;
    if (limitTakesPermissions(this.harness, this.#toolsWords)) return null;
    const fixed = new Set(this.#lockedFixed.map((item) => item.name));
    return permWords(this.harness, this.fields as PanelField[], this.#panelValues, this.#mode, fixed);
  }

  /** The chip that says whether the agent asks before acting, after the harness and model. */
  #permChip() {
    const words = this.#permWords;
    if (words === null) return nothing;
    const open = this.menu === "perm";
    return html`<span class=${open ? "anchor open" : "anchor"} data-chip="perm"><button type="button"
      class=${words.danger ? "pchip dg" : "pchip"} aria-haspopup="true" aria-expanded=${open ? "true" : "false"}
      aria-label=${`${PERMISSIONS}: ${words.text}`} ?disabled=${this.#cloud}
      @click=${() => { this.menu = open ? "" : "perm"; }}>${words.text}<span class="v" aria-hidden="true">▾</span></button>${
      open ? this.#permMenu(words) : nothing}</span>`;
  }

  #permMenu(words: PermWords) {
    return html`<div class="menu permm" data-menu="perm">
      ${words.rows.map((row) => this.#permList(row))}
      ${words.counted.length === 0 ? nothing : html`<div data-list="counted">${words.counted.map((row) =>
        html`<div class=${row.danger ? "line dg" : "line"} data-counted=${row.name}><span>${row.label}</span> <span
          class="t">${row.value}</span></div>`)}</div>`}
      <button type="button" class="row all" data-all="access" @click=${() => this.#openAccess("")}><span
        aria-hidden="true"></span><span class="name">${ALL_IN_OPTIONS}</span></button>
    </div>`;
  }

  /** One main row's choices, each its phrase and, dim, the catalog's own value; a held-back
   * value that can do harm asks under them. */
  #permList(row: PermList) {
    const held = this.pending?.name === row.name ? this.pending.value : null;
    return html`<div data-list=${row.name}><div class="hd">${row.label}</div>${row.choices.map((choice) =>
      html`<button type="button" class=${choice.danger ? "row dg" : "row"} data-value=${choice.value}
        data-current=${choice.current ? "true" : "false"} ?disabled=${row.fixed}
        @click=${() => this.#pickPerm(row, choice.value)}><span aria-hidden="true">${choice.current ? "✓" : ""}</span><span
        class="name">${choice.phrase}</span><span class="t">${choice.word}</span></button>`)}
      ${held === null ? nothing : this.#menuAsk(row.field, held)}</div>`;
  }

  /** What a held-back value does and that it lasts one launch, with `Turn on` and `Cancel`. */
  #menuAsk(field: PanelField, value: string) {
    const [does, lasts] = dangerSentences(field, value);
    return html`<div class="ask" data-ask=${field.name}><p>${does} ${lasts}</p><div><button type="button" class="on"
      @click=${() => { this.#turnOn(field); this.#closeChipMenu(); }}>Turn on</button><button type="button"
      @click=${() => { this.pending = null; }}>Cancel</button></div></div>`;
  }

  #pickPerm(row: PermList, value: string): void {
    if (row.fixed) return;
    if (this.#change(row.field, { name: row.name, value })) this.#closeChipMenu();
  }

  /** Closes a chip's menu and gives the focus back to its chip. */
  #closeChipMenu(): void {
    const face = this.renderRoot.querySelector<HTMLElement>(".anchor.open > button");
    this.menu = "";
    face?.focus();
  }

  /** Opens the panel at Access, and at its subgroup `sub` when one is named. */
  #openAccess(sub: string): void {
    this.menu = "";
    if (!this.panel) this.#togglePanel();
    this.opened = new Set([...this.opened, "access", ...(sub === "" ? [] : [`access/${sub}`])]);
  }

  /** The chip that says which tools the agent may use, after the Permissions chip. */
  #toolsChip() {
    const words = this.#toolsWords;
    if (words === null) return nothing;
    const open = this.menu === "tools";
    const gone = this.toolsGone && !open;
    return html`<span class=${open ? "anchor open" : gone ? "anchor gone" : "anchor"} data-chip="tools"><button
      type="button" class="tchip" aria-haspopup="true" aria-expanded=${open ? "true" : "false"}
      aria-label=${`${TOOLS}: ${words.text}`} ?disabled=${this.#cloud}
      @click=${() => { this.menu = open ? "" : "tools"; }}>${words.text}<span class="v" aria-hidden="true">▾</span></button>${
      open ? this.#toolsMenu(words) : nothing}</span>`;
  }

  #toolsMenu(words: ToolsWords) {
    const item = (limit: string, said: string) => html`<button type="button" class="row" data-limit=${limit}
      data-current=${words.limit === limit ? "true" : "false"} @click=${() => this.#pickLimit(limit)}><span
      aria-hidden="true">${words.limit === limit ? "✓" : ""}</span><span class="name">${said}</span></button>`;
    return html`<div class="menu toolsm" data-menu="tools">
      ${item("none", ALL_TOOLS)}${item("read-only", READ_ONLY)}${item("listed", A_LIST)}
      ${words.narrowing.length === 0 ? nothing : html`<div data-list="narrowing">${words.narrowing.map((row) =>
        html`<div class="line" data-narrowing=${row.name}><span>${row.label}</span> <span class="t">${row.value}</span></div>`)}</div>`}
      ${words.goes === "" ? nothing : html`<p class="hint" data-goes>${words.goes}</p>`}
    </div>`;
  }

  /** Sets the tool limit from the chip's menu. `A list…` opens Options at the limit's rows.
   * A limit lets go of the rows it composes, set in the box or filled from the last launch,
   * since a launch that sets one beside it is refused; `All tools` and `Read-only` let go of
   * a list, which only a listed limit takes. */
  #pickLimit(limit: string): void {
    const fields = this.fields as PanelField[];
    if (limit === "listed") {
      this.#openAccess(fields.find((field) => field.name === LIMIT)?.sub ?? "");
      return;
    }
    const words = this.#toolsWords;
    const row = fields.find((field) => field.name === LIMIT);
    if (row === undefined || words === null) return;
    this.#edited(LIMIT, LIMIT_LIST);
    let options = withOption(this.options, row, limit, fields);
    const list = fields.find((field) => field.name === LIMIT_LIST);
    if (list !== undefined) options = withOption(options, list, [], fields);
    if (limit !== "none") {
      options = Object.fromEntries(Object.entries(options).filter(([name]) => !words.composes.includes(name)));
      if (words.composes.some((name) => Object.hasOwn(this.filled, name))) {
        this.filled = withoutFill(this.filled, ...words.composes);
      }
      if (this.pending !== null && words.composes.includes(this.pending.name)) this.pending = null;
    }
    this.options = options;
    this.#closeChipMenu();
  }

  /** Lets the Tools chip leave the row when the row can't hold every control on one line,
   * by measure, so a side panel that narrows the box counts as a narrow window does. At
   * 720 px and under nothing leaves: the row wraps. The chip's width is measured where it
   * stands hidden too, so the answer doesn't swing back and forth. */
  #fitTools = (): void => {
    const row = this.renderRoot.querySelector<HTMLElement>(".boxrow");
    const left = row?.querySelector<HTMLElement>(".left");
    const chip = left?.querySelector<HTMLElement>('[data-chip="tools"]');
    const button = row?.querySelector<HTMLElement>(".split");
    let gone = false;
    if (row && left && chip && button && !matchMedia(NARROW_QUERY).matches) {
      const parts = [...left.children] as HTMLElement[];
      const gap = parseFloat(getComputedStyle(left).columnGap) || 0;
      const need = parts.reduce((sum, part) => sum + part.getBoundingClientRect().width, 0)
        + gap * Math.max(0, parts.length - 1) + ROW_GAP_PX + button.getBoundingClientRect().width;
      gone = need > row.clientWidth;
    }
    if (gone !== this.toolsGone) this.toolsGone = gone;
  };

  // --- the `+` ------------------------------------------------------------------------------

  /** The dim `+` at the left of the chip, and its menu while it is open. */
  #plus() {
    if (this.fields.length === 0) return nothing;
    const open = this.menu === "plus";
    return html`<span class=${open ? "anchor open" : "anchor"}><button type="button" class="plus" aria-haspopup="true"
      aria-expanded=${open ? "true" : "false"} aria-label=${PLUS_LABEL} ?disabled=${this.#cloud || this.#onAgain}
      @click=${this.#togglePlus}>+</button>${
      open ? this.#plusMenu() : nothing}</span>`;
  }

  /** Opens or closes the `+` menu; each open reads the past sessions again. */
  #togglePlus(): void {
    this.menu = this.menu === "plus" ? "" : "plus";
    this.fileField = "";
    if (this.menu === "plus") void this.#readPasts();
  }

  async #readPasts(): Promise<void> {
    const asked = (this.#pastsAsked += 1);
    this.pasts = null;
    const answer = await api("launcher", SESSIONS_READ);
    if (asked !== this.#pastsAsked) return;
    const read = answer.status === 200 ? parsePasts(answer.data) : null;
    this.pasts = read !== null && read.state === "up" ? read.sessions : [];
  }

  #plusMenu() {
    const last = lastSession(this.pasts ?? [], this.pick, this.#actor, this.#home);
    const file = takesBriefFile(this.fields);
    const handoff = takesHandoff(this.fields) ? handoffOf(this.fields, this.set) : undefined;
    return html`<div class="menu plusm" data-menu="plus">
      ${file ? html`<button type="button" class="row" data-plus="brief-file"
        data-current=${this.briefFile === "" ? "false" : "true"} @click=${() => this.#openFileField("brief")}><span
        aria-hidden="true">${this.briefFile === "" ? "" : "✓"}</span><span class="name">${BRIEF_FROM_FILE}</span></button>`
        : nothing}
      ${handoff === undefined ? nothing : html`<button type="button" class="row" data-plus="handoff"
        data-current=${handoff === null ? "false" : "true"} @click=${() => this.#openFileField("handoff")}><span
        aria-hidden="true">${handoff === null ? "" : "✓"}</span><span class="name">${HANDOFF_FROM_FILE}</span></button>`}
      ${noneToContinue(this.pick) ? html`<div class="row none" data-plus="continue" aria-disabled="true"><span
        aria-hidden="true"></span><span class="name">${CONTINUE_LAST}<span class="d">${noneWords(this.pick)}</span></span></div>`
        : last === null ? nothing : html`<button type="button" class="row" data-plus="continue"
        @click=${() => void this.#continue(last)}><span aria-hidden="true"></span><span class="name">${CONTINUE_LAST}<span
        class="d">${continueWords(last)}</span></span></button>`}
      ${this.fileField === "brief" ? html`<input class="find" type="text" aria-label=${BRIEF_FILE_FIELD}
        placeholder=${BRIEF_FILE_FIELD} autocomplete="off" spellcheck="false" .value=${this.briefFile}
        @keydown=${this.#fileKey}>` : nothing}
      ${this.fileField === "handoff" ? html`<input class="find" type="text" aria-label=${HANDOFF_FILE_FIELD}
        placeholder=${HANDOFF_FILE_FIELD} autocomplete="off" spellcheck="false" .value=${handoff ?? ""}
        @keydown=${this.#handoffKey}>` : nothing}
    </div>`;
  }

  #openFileField(which: "brief" | "handoff"): void {
    this.fileField = which;
    void this.updateComplete.then(() => this.renderRoot.querySelector<HTMLInputElement>(".plusm .find")?.focus());
  }

  /** Enter in the path field sets the brief file, or takes it off when the field is empty. */
  #fileKey(event: KeyboardEvent): void {
    if (event.key !== "Enter") return;
    event.preventDefault();
    this.#setFile((event.target as HTMLInputElement).value.trim());
    this.menu = "";
    this.fileField = "";
    void this.updateComplete.then(() => (this.renderRoot.querySelector<HTMLElement>(this.briefFile === "" ? "textarea" : ".go"))
      ?.focus());
  }

  /** Enter in the handoff's path field sets the handoff, or clears it when the field is
   * empty. The box keeps its text and the caret goes back to it. */
  #handoffKey(event: KeyboardEvent): void {
    if (event.key !== "Enter") return;
    event.preventDefault();
    this.#setHandoff((event.target as HTMLInputElement).value.trim());
    this.menu = "";
    this.fileField = "";
    void this.updateComplete.then(() => (this.briefFile === "" ? this.#box() : this.renderRoot.querySelector<HTMLElement>(".go"))
      ?.focus());
  }

  /** Sets the handoff, "" to clear it. The lines of a launch that has ended go, as at an edit
   * of the box. */
  #setHandoff(path: string): void {
    this.handoff = path;
    const next = edited(this.flight);
    if (next !== this.flight) {
      this.flight = next;
      this.#stopFollow();
      this.#pressed += 1;
    }
  }

  /** The dim line under the box while a handoff is sent, whether set through the `+` or
   * filled by the user's defaults or the preset: its path, home written `~`, and `Clear`. */
  #handoffLine() {
    const path = takesHandoff(this.fields) ? handoffOf(this.fields, this.set) : null;
    if (path === null) return nothing;
    return html`<div class="changed" data-handoff><span><span class="k">${HANDOFF_FROM_FILE}</span> <b
      class="file">${tilde(path, this.#home)}</b></span><button type="button" aria-label=${`${CLEAR_FILE} the handoff`}
      @click=${() => {
        this.#setHandoff("");
        void this.updateComplete.then(() => this.#box()?.focus());
      }}>${CLEAR_FILE}</button></div>`;
  }

  /** Sets the brief file, "" for none. The lines of a launch that has ended go, as at an edit
   * of the box. */
  #setFile(path: string): void {
    this.briefFile = path;
    const next = edited(this.flight);
    if (next !== this.flight) {
      this.flight = next;
      this.#stopFollow();
      this.#pressed += 1;
    }
  }

  /** The dim line under the box while a brief file is set: the file, and `Clear`. */
  #fileLine() {
    if (this.briefFile === "") return nothing;
    return html`<div class="changed" data-brief-file><span><span class="k">${BRIEF_FROM_FILE}</span> <b
      class="file">${this.briefFile}</b></span><button type="button" aria-label=${`${CLEAR_FILE} the brief file`}
      @click=${() => {
        this.#setFile("");
        void this.updateComplete.then(() => this.#box()?.focus());
      }}>${CLEAR_FILE}</button></div>`;
  }

  /** A click on `Continue the last session`: the session resumed at once with the box's text
   * as its brief, or the brief file while one is set, its lines under the box, or its command
   * copied. A resume that starts lets go of the box's text or the file as a launch does; the
   * panel and the fill stay as they are. */
  async #continue(past: Past): Promise<void> {
    if (inFlight(this.flight)) return;
    const mine = (this.#pressed += 1);
    this.#stopFollow();
    const body = resumeBody(past, this.brief, this.briefFile);
    this.#sentFile = this.briefFile === "" ? null : this.briefFile;
    this.#sent = this.#sentFile === null ? this.brief : null;
    this.#sentOn = {};
    this.#sentName = {};
    this.#sentHandoff = null;
    this.menu = "";
    this.flight = PRESSED;
    const sent = resumeSent(await api("launcher", "api/resume", body));
    if (mine !== this.#pressed) return;
    if (sent.copy !== null) {
      await this.#copy(mine, sent.copy, []);
      return;
    }
    this.flight = sent.flight;
    if (following(this.flight)) this.#follow(mine);
  }

  // --- the Options panel ----------------------------------------------------------------------

  #togglePanel(): void {
    if (this.panel) this.#closePanel();
    else {
      this.#closeSheet(false);
      this.childSheet = null;
      this.panel = true;
      this.menu = "";
    }
  }

  /** Closes the panel, and the name's editor with it, and gives the focus back to the word
   * that opens it. */
  #closePanel(): void {
    this.#keptClosed = this.#agentCard?.name ?? null;
    this.panel = false;
    this.query = "";
    this.draft = null;
    this.nameSaid = "";
    void this.updateComplete.then(() => this.renderRoot.querySelector<HTMLElement>(".opt")?.focus());
  }

  /** Opens or closes a group or a subgroup, by its key. */
  #toggleOpen(key: string): void {
    const next = new Set(this.opened);
    if (!next.delete(key)) next.add(key);
    this.opened = next;
  }

  /** Takes one change of a row from the form renderer that draws it. A value that can do
   * harm is held back until `Turn on` is pressed under it; any other value is set, and
   * lets go of one held back for the row. */
  #optionChanged(field: PanelField, event: CustomEvent<FormChange>): void {
    event.stopPropagation();
    this.#change(field, event.detail);
  }

  /** One change of a row, from the panel or a chip's menu: a value that can do harm is held
   * back for `Turn on`, any other is set. Says whether it was set. */
  #change(field: PanelField, change: FormChange): boolean {
    const now = valueNow(field, this.#values);
    const next = changedValue(field, now, change);
    if (asksFirst(field, now, next)) {
      this.pending = { name: field.name, value: next as string };
      return false;
    }
    if (this.pending?.name === field.name) this.pending = null;
    this.#edited(field.name);
    this.options = withOption(this.options, field, next, this.fields as PanelField[]);
    return true;
  }

  /** Sets the value held back for a row. */
  #turnOn(field: PanelField): void {
    if (this.pending?.name !== field.name) return;
    this.#edited(field.name);
    this.options = withOption(this.options, field, this.pending.value, this.fields as PanelField[]);
    this.pending = null;
  }

  /** Puts every changed row back to what the form is filled with. The box's text, the
   * place, the chip's choices and where the launch runs are not changed rows and stay. */
  #reset(): void {
    this.options = {};
    this.pending = null;
    this.#nameFromAddress = false;
  }

  /** The rows changed in the panel, as the line under the box names them. */
  get #changes(): Change[] {
    return changes(this.fields as PanelField[], this.options);
  }

  /** The word beside the chip that opens the panel, once there is something to draw in it,
   * with the number of changed rows and of values filled from the last launch, in the
   * warning colour while a filled value can do harm. */
  #optionsWord() {
    if (!this.#optionsSays) return nothing;
    const count = this.#changes.length;
    const filled = this.#fillList;
    const danger = filled.some((row) => row.danger);
    const word = optionsWord(count, filled.length, this.#fillAt === null);
    const shown = this.#agentCard?.name ?? "";
    const agent = shown !== "" && shown === this.#menuAgent ? shown : "";
    const classes = ["opt", ...(count > 0 || filled.length > 0 ? ["on"] : []), ...(danger ? ["dg"] : [])];
    return html`<button type="button" class=${classes.join(" ")} aria-expanded=${this.panel ? "true" : "false"}
      aria-label=${optionsLabel(word, agent, danger)} ?disabled=${this.#onPast || this.#cloud}
      @click=${this.#togglePanel}>${word}</button>`;
  }

  /** Whether Options has something to say: the form's rows, else a preset applied or a
   * problem of the presets file, which it then holds with no rows. */
  get #optionsSays(): boolean {
    return this.fields.length > 0 || this.preset.kind !== "" || fileProblems(this.problems).length > 0;
  }

  /** Whether the form was read for the preset now in the box. */
  get #currentForm(): boolean {
    return this.#form !== null && sameChoice(this.#formChoice, this.preset);
  }

  /** The card of the agent the box has on, on top of Options; null while none is. An agent
   * is on while a seat or a project preset is applied, or a comms name is set. */
  get #agentCard(): AgentCard | null {
    if (this.pick === null) return null;
    const on = this.#agentOn;
    const choice = this.preset.kind === "" ? null : this.preset;
    const current = this.#currentForm;
    const projectName = current ? this.#buttonAgentName : null;
    const name = (current ? on.name : null) ?? on.seat ?? (choice?.kind === "project" ? projectName ?? choice.name : null);
    if (name === null || name === "") return null;
    const fields = current ? this.fields as PanelField[] : [];
    const rows = offRows(fields, this.baseFields as PanelField[], this.options, this.#fill);
    const off = choice === null || !current ? null : presetOff(choice, fields, this.options, rows);
    const names = choice?.kind === "project" && projectName !== null ? namesLine(this.agentNames, choice) : null;
    return agentCard({
      name, choice, preset: choice === null ? null : this.#presetOf(choice), harness: this.harness, fields,
      values: { ...this.#panelValues, ...this.chosen }, mode: this.#mode, fixed: new Set(this.#lockedFixed.map((item) => item.name)),
      refused: current && this.#form?.refused != null, running: this.running, names: this.agentNames, held: this.heldPlaces,
      nameLine: names, off, children: choice === null ? [] : this.#attached,
      childPresets: this.childPresets, problems: this.problems,
    });
  }

  /** The card drawn with its acts. */
  #cardPart(card: AgentCard) {
    return cardView(card, {
      edit: () => { if (card.preset !== null) this.#editPreset(card.preset); },
      noPreset: () => this.#useNoPreset(),
      openRow: (row: CardRow) => this.#openCardRow(row),
      helper: (helper: CardHelper, mode: "copy" | "edit") => {
        if (helper.summary !== null) this.#openChildSheet(openChild(helper.summary, mode === "copy" ? "copy" : "edit"));
      },
      openHref: (holder: RunningEntry) => hrefOf(this.#openPlace(holder)),
      openHolder: (event: MouseEvent, holder: RunningEntry) => this.#openHolder(event, holder),
      placeHref: (place: SessionPlace) => hrefOf(place),
      openPlace: (event: MouseEvent, place: SessionPlace) => this.#openAt(event, place),
    });
  }

  /** The card's `Use no preset`: takes the preset off, keeps the place, and lets go of a comms
   * name the pick filled. Options stays open while it has something to say; with no rows
   * to draw and nothing else to hold it closes, and the caret goes back to the box. */
  #useNoPreset(): void {
    this.#dropName(true);
    this.#pickPreset(NO_PRESET);
    if (this.#optionsSays) return;
    this.panel = false;
    void this.updateComplete.then(() => this.#box()?.focus());
  }

  /** A press on a row of the card: opens its group, and its subgroup, in Options and brings
   * it into view; the Model row opens the harness and model chip's menu. */
  #openCardRow(row: CardRow): void {
    if (row.group === "") {
      this.menu = "chip";
      this.older = false;
      void this.updateComplete.then(() => this.renderRoot.querySelector<HTMLElement>(
        '[data-menu="chip"] [data-list="model"] [data-current="true"]')?.focus());
      return;
    }
    this.query = "";
    this.opened = new Set([...this.opened, row.group, ...(row.sub === "" ? [] : [`${row.group}/${row.sub}`])]);
    void this.updateComplete.then(() => {
      const at = this.renderRoot.querySelector<HTMLElement>(
        row.sub === "" ? `.panel [data-group="${row.group}"]` : `.panel [data-sub="${row.group}/${row.sub}"]`);
      at?.scrollIntoView({ block: "nearest" });
    });
  }

  /** The line under the box that names each changed row, with `Reset`; absent with none. */
  #changed() {
    const rows = this.#changes;
    if (rows.length === 0) return nothing;
    return html`<div class="changed" data-line="changed"><span><span class="k">${CHANGED}</span> ${rows.map((row, at) =>
      html`${at === 0 ? nothing : html`<span class="sep" aria-hidden="true">·</span>`}<b class=${row.danger ? "dg" : ""}
        data-change=${row.name}>${row.label}</b>`)}</span><button type="button" @click=${this.#reset}>${RESET}</button></div>`;
  }

  /** The line under the box naming the permission rows the applied preset sets off the
   * user's usual values; absent with none. */
  #presetLine() {
    const fields = this.fields as PanelField[];
    const rows = offRows(fields, this.baseFields as PanelField[], this.options, this.#fill);
    const off = presetOff(this.#formChoice, fields, this.options, rows);
    if (off === null) return nothing;
    return html`<div class="changed" data-line="preset"><span>${off.lead} ${off.labels.map((word, at) =>
      html`${at === 0 ? "" : ", "}<b class=${word.danger ? "dg" : ""} data-off=${word.text}>${word.text}</b>`)} ${
      off.tail}</span></div>`;
  }

  /** A closed group's or subgroup's summary: its values, the ones that can do harm in the
   * warning colour. */
  #summary(words: Word[]) {
    if (words.length === 0) return DEFAULTS;
    return words.map((word, at) => html`${at === 0 ? "" : " · "}<span class=${word.danger ? "dg" : ""}>${word.text}</span>`);
  }

  #panel() {
    const current = this.#currentForm;
    const fields = current ? this.fields as PanelField[] : [];
    const finding = this.query.trim() !== "";
    const card = this.#agentCard;
    const head = html`<div class="ph"><b>Options</b><button type="button" class="close" @click=${this.#closePanel}>Close</button></div>
      ${this.#fileFaults()}${card === null ? nothing : this.#cardPart(card)}${current ? this.#fillBlock() : nothing}`;
    if (fields.length === 0) {
      return html`<aside class="panel" aria-label="Options" data-panel>${head}${this.unread === null || this.unread === ""
        ? nothing : html`<p class="punread" data-panel-line="unread">The launch form can't be read: ${this.unread}.</p>`}</aside>`;
    }
    return html`<aside class="panel" aria-label="Options" data-panel>
      ${head}
      <input class="pfind" type="text" aria-label="Find an option" placeholder="Find an option" autocomplete="off"
        spellcheck="false" .value=${this.query}
        @input=${(event: Event) => { this.query = (event.target as HTMLInputElement).value; }}>
      ${finding ? this.#found(fields) : panelGroups(fields, this.#panelValues, this.#mode).map((group) => this.#group(group))}
    </aside>`;
  }

  #found(fields: PanelField[]) {
    const rows = findRows(fields, this.query, this.#panelValues, this.#mode);
    if (rows.length === 0) return html`<p class="none" role="status">${NO_MATCH}</p>`;
    return html`<div class="found">${rows.map((row) => this.#optionRow(row, row.where))}</div>`;
  }

  #group(group: PanelGroup) {
    const open = this.opened.has(group.key);
    return html`<button type="button" class="cat" data-group=${group.key} aria-expanded=${open ? "true" : "false"}
        @click=${() => this.#toggleOpen(group.key)}><span><span class="ar" aria-hidden="true">${open ? "▾" : "▸"}</span><b>${
        group.title}</b></span><span class="sum">${open ? "" : this.#summary(group.words)}</span></button>
      ${open ? html`<div class="catbody" data-body=${group.key}>${group.subs.map((sub) => this.#sub(group, sub))}</div>` : nothing}`;
  }

  /** A subgroup: its line, and its rows while it is open. The rows with no subgroup are
   * drawn under the group itself. */
  #sub(group: PanelGroup, sub: PanelSub) {
    if (sub.name === "") return html`<div class="loose">${sub.rows.map((row) => this.#optionRow(row))}</div>`;
    const key = `${group.key}/${sub.name}`;
    const open = this.opened.has(key);
    return html`<button type="button" class="sub" data-sub=${key} aria-expanded=${open ? "true" : "false"}
        @click=${() => this.#toggleOpen(key)}><span><span class="ar" aria-hidden="true">${open ? "▾" : "▸"}</span>${
        sub.name}</span><span class="sum">${open ? "" : this.#summary(sub.words)}</span></button>
      ${open ? html`<div class="subopen">${isToolsView(group.key, sub) ? this.#tools(sub)
        : sub.rows.map((row) => this.#optionRow(row))}</div>` : nothing}`;
  }

  // --- Tools > Built-in ----------------------------------------------------------------------

  /** Writes the two rows of rules as `change` leaves the three rows read now. */
  #setTools(change: (now: ToolLists) => ToolLists): void {
    const fields = this.fields as PanelField[];
    const now = toolLists(fields, this.#values);
    const next = change(now);
    this.#edited(...([ALLOWED, DENIED] as const).filter((name) => !same(now[name], next[name])));
    this.options = withTools(this.options, fields, next, now);
  }

  /** The Tools view: the set of built-in tools as its own row, a line per tool the page
   * names, and every rule no line draws. */
  #tools(sub: PanelSub) {
    const now = toolLists(this.fields as PanelField[], this.#values);
    const others = otherRules(now);
    return html`${sub.rows.filter((row) => row.name !== ALLOWED && row.name !== DENIED).map((row) => this.#optionRow(row))}
      <div data-view="tools">${toolLines(now).map((line) => this.#toolLine(line))}</div>
      ${others.length === 0 ? nothing : html`<div class="others" data-rules="other"><div class="oh">${OTHER_RULES}</div>${
        this.#rules(others)}</div>`}`;
  }

  #toolLine(line: ToolLine) {
    const key = `tool/${line.tool}`;
    const open = line.rules.length > 0 && this.opened.has(key);
    const word = (said: ToolWord) => html`<button type="button" class=${line.boxed === said ? "s" : ""}
      aria-pressed=${line.boxed === said ? "true" : "false"}
      @click=${() => this.#setTools((now) => pressTool(now, line.tool, said))}>${said}</button>`;
    return html`<div class=${line.dim ? "tool dim" : "tool"} data-tool=${line.tool}><span class="nm">${line.tool}${
        line.rules.length === 0 ? nothing : html`<button type="button" class="rc" aria-expanded=${open ? "true" : "false"}
          @click=${() => this.#toggleOpen(key)}>${rulesWord(line.rules.length)}</button>`}${
        line.dim ? html`<i>${NOT_IN_SET}</i>` : nothing}</span><span class="tri" role="group"
        aria-label=${line.tool}>${word("allow")}${word("deny")}</span></div>
      ${open ? html`<div class="rules" data-rules=${line.tool}>${this.#rules(line.rules)}</div>` : nothing}`;
  }

  /** Rules, each with the row it is in and `Remove`. */
  #rules(rules: ToolRule[]) {
    const fields = this.fields as PanelField[];
    const label = (name: string) => {
      const field = fields.find((row) => row.name === name);
      return field === undefined ? name : rowLabel(field);
    };
    return rules.map((rule) => html`<div class="rule" data-rule=${rule.entry}><span class="re">${rule.entry}</span><span
      class="rl">${label(rule.row)}</span><button type="button" aria-label=${`Remove ${rule.entry}`}
      @click=${() => this.#setTools((now) => withoutRule(now, rule))}>Remove</button></div>`);
  }

  /** One row: where it sits when the find field found it, the mark of a hidden flag, and
   * the form renderer's control for its kind, showing the value held back for the row while
   * one is. A row whose value can do harm has its name and control in the warning colour. */
  #optionRow(row: PanelRow, where = "") {
    if (row.name === NAME_ROW) return this.#nameRow(row, where);
    if (row.name === ACCOUNT_ROW && (this.#form?.accounts.length ?? 0) > 0) return this.#accountRow(row, where);
    const field = row.field;
    const fixed = this.#fixed.find((item) => item.name === row.name);
    const shown = fixed !== undefined ? fixedField(field, this.#form, fixed, this.#target) : field;
    const held = this.pending?.name === row.name ? this.pending.value : null;
    return html`<div class=${row.danger ? "prow dg" : "prow"} data-row=${row.name}>
      ${where === "" && !row.hidden ? nothing : html`<div class="at"><span>${where}</span>${
        row.hidden ? html`<span data-mark="hidden">${HIDDEN_FLAG}</span>` : nothing}</div>`}
      <moxi-ui-form mode="each" .fields=${[drawnField(shown, held ?? valueNow(field, this.#panelValues))]}
        @moxi-change=${(event: CustomEvent<FormChange>) => this.#optionChanged(field, event)}></moxi-ui-form>
      ${held === null ? this.#fromLast(row) : nothing}
      ${this.#ask(row, held)}
    </div>`;
  }

  /** Under a value filled from the last launch: when that launch was made, and `Clear`; in
   * the warning colour for a value that can do harm. Under a filled identity comms refuses a
   * launch under, comms' refusal. */
  #fromLast(row: PanelRow) {
    const fill = this.#fill;
    if (!Object.hasOwn(fill, row.name) || this.last === null) return nothing;
    return html`<div class=${isDanger(row.field, fill[row.name]) ? "came dg" : "came"} data-from=${row.name}><span>${
      fromLast(this.#lastWhen)}</span><button type="button" aria-label=${`${CLEAR} ${row.label}`}
      @click=${() => this.#clear(row.name)}>${CLEAR}</button></div>${this.#refusedBeside(row.name)}`;
  }

  /** Under a value that can do harm: what it does and that it holds for this launch only.
   * While the value is held back, `Turn on` sets it and `Cancel` lets it go; once the user
   * set it the sentences stay until a launch with it starts or its command is copied. A
   * value the form was filled with says nothing here. */
  #ask(row: PanelRow, held: string | null) {
    const field = row.field;
    const set = Object.hasOwn(this.options, row.name) && row.danger ? this.options[row.name] : null;
    const value = held ?? (typeof set === "string" ? set : null);
    if (value === null) return nothing;
    const [does, lasts] = dangerSentences(field, value);
    return html`<div class="ask" data-ask=${row.name}><p>${does} ${lasts}</p>${held === null ? nothing
      : html`<div><button type="button" class="on" @click=${() => this.#turnOn(field)}>Turn on</button><button
          type="button" @click=${() => { this.pending = null; }}>Cancel</button></div>`}</div>`;
  }

  // --- the side sheet --------------------------------------------------------------------------

  /** Reads the form into the open sheet. An existing preset is read as itself, then the
   * same harness with no preset for what Clear shows. A new preset is read with no
   * preset, and Start from's own keys are laid on that. `harnessAsked` reads that
   * harness instead. `focusName` puts the caret in Name once the form arrives. A read
   * the sheet has since closed, or that is for another preset, is dropped. */
  async #loadSheet(harnessAsked = "", focusName = true): Promise<void> {
    const sheet = this.sheet;
    if (sheet === null) return;
    const asked = (this.#sheetAsked += 1);
    const named = sheet.named;
    const kind = sheet.kind;
    const creating = sheet.creating;
    const held = sheet.held;
    const choice: Choice = creating ? NO_PRESET : { kind, name: named };
    const harness = creating ? harnessAsked || (typeof held.harness === "string" ? held.harness : "") : harnessAsked;
    const answer = await api("launcher", formPath(choice, harness));
    if (!this.#sheetStill(asked, kind, named)) return;
    const form = answer.status === 200 ? parseForm(answer.data) : null;
    if (form === null || form.state === "error") {
      this.#sheetSay("no-form", "the preset's form could not be read", "close the sheet and try again");
      return;
    }
    let shown = form;
    let base: Form;
    if (creating) {
      shown = overlayOwn(form, held);
      base = form;
    } else {
      const baseAnswer = await api("launcher", formPath(NO_PRESET, form.harness));
      if (!this.#sheetStill(asked, kind, named) || this.sheet === null) return;
      const baseRead = baseAnswer.status === 200 ? parseForm(baseAnswer.data) : null;
      base = baseRead !== null && baseRead.state !== "error" ? baseRead
        : { state: "up" as const, detail: null, harness: form.harness, rows: [], refused: null, modes: [], accounts: [] };
    }
    if (!this.#sheetStill(asked, kind, named) || this.sheet === null) return;
    const filledFor: Choice = creating ? { kind, name: "" } : choice;
    const fields = presentFields(fieldsFor(this.#catalog, form.harness) as PanelField[], shown, filledFor);
    const previous = this.sheet.form;
    const harnessChanged = previous !== null && previous.harness !== "" && previous.harness !== form.harness;
    const adopted = adoptForms(this.sheet, fields, shown, base, harnessChanged);
    this.sheet = adopted.saving ? { ...adopted, saving: false } : adopted;
    if (previous === null && focusName) void this.updateComplete.then(() => this.#focusSheetName());
  }

  /** Puts the focus on the sheet itself as soon as it is drawn, so a key pressed while its
   * form is read, Escape among them, reaches the piece. The control that opened it may
   * be gone by then, and the name field is drawn only once the form arrives. */
  #focusSheet(): void {
    void this.updateComplete.then(() => this.renderRoot.querySelector<HTMLElement>("[data-sheet]")?.focus());
  }

  /** Puts the caret in the sheet's name field, once its control is drawn. */
  #focusSheetName(): void {
    const form = this.renderRoot.querySelector("[data-sheet] [data-row='name'] moxi-ui-form");
    const focus = (): void => form?.shadowRoot?.querySelector<HTMLInputElement>("input")?.focus();
    if (form !== null && "updateComplete" in form) void (form as LitElement).updateComplete.then(focus);
    else focus();
  }

  /** Whether the sheet `asked` is still the one open on `kind` and `named`. */
  #sheetStill(asked: number, kind: Kind, named: string): boolean {
    return this.isConnected && asked === this.#sheetAsked && this.sheet !== null
      && this.sheet.kind === kind && this.sheet.named === named;
  }

  /** A refusal with no row, shown at the top of the sheet. */
  #sheetSay(code: string, problem: string, hint: string): void {
    if (this.sheet === null) return;
    const next = applyAnswer(this.sheet, {
      refused: { code, row: null, problem, hint }, rows: [], changed: false, preset: null, problems: [],
    });
    if (next !== null) this.sheet = next;
  }

  /** One change of a sheet row. A new harness reads that harness's form. */
  #sheetChanged(field: PanelField, event: CustomEvent<FormChange>): void {
    event.stopPropagation();
    const sheet = this.sheet;
    if (sheet === null) return;
    const next = editField(sheet, field, event.detail);
    this.sheet = next;
    const harness = next.edited.harness;
    const loaded = next.form?.harness ?? "";
    if (typeof harness === "string" && harness !== "" && harness !== loaded) void this.#loadSheet(harness);
  }

  #sheetClear(name: string): void {
    if (this.sheet === null) return;
    this.sheet = clearRow(this.sheet, name);
  }

  #sheetReplace(name: string): void {
    if (this.sheet === null) return;
    this.sheet = replaceRow(this.sheet, name);
  }

  /** The name field's text, read from its control so a press that leaves the field sees
   * what was typed. Null when the control is not drawn. */
  #typedName(): string | null {
    const form = this.renderRoot.querySelector("[data-sheet] [data-row='name'] moxi-ui-form");
    const input = form?.shadowRoot?.querySelector("input");
    return input === null || input === undefined ? null : input.value;
  }

  /** Writes the sheet through `/api/preset`. An accepted save closes it and reads the
   * presets again; the applied preset's form is read again too. A refusal stays, under
   * the row it names. */
  async #saveSheet(): Promise<void> {
    let sheet = this.sheet;
    if (sheet === null) return;
    const typed = this.#typedName();
    if (typed !== null && typed !== sheet.name) {
      sheet = editName(sheet, typed);
      this.sheet = sheet;
    }
    if (!canSave(sheet)) {
      if (sheet.form !== null && sheet.name.trim() === "") this.#focusSheetName();
      return;
    }
    const body = presetSave(sheet, this.#sheetChildFields(sheet));
    if (body === null) return;
    const named = sheet.named;
    const kind = sheet.kind;
    const asked = this.#sheetAsked;
    const nextName = sheet.name.trim();
    this.sheet = { ...sheet, saving: true };
    const answer = await api("launcher", "api/preset", body);
    if (!this.#sheetStill(asked, kind, named) || this.sheet === null) return;
    const saved = answer.status === 200 ? parseSaved(answer.data) : null;
    const taken: Saved = saved ?? {
      refused: { code: "no-answer", row: null, problem: "the preset was not saved", hint: "try again" },
      rows: [], changed: false, preset: null, problems: [],
    };
    const next = applyAnswer(this.sheet, taken);
    if (next !== null) {
      this.sheet = next;
      return;
    }
    const applied = sameChoice(this.preset, { kind, name: named });
    // The saved table stands in the presets at once, so a sheet opened before the read
    // below answers holds what the file holds, not the table this save replaced.
    const savedPreset = taken.preset;
    if (savedPreset !== null) {
      const mine = (item: Preset): boolean => item.kind === kind && item.name === named;
      this.presets = this.presets.some(mine) ? this.presets.map((item) => (mine(item) ? savedPreset : item))
        : [...this.presets, savedPreset];
    }
    this.#closeSheet(false);
    await this.#readPresets();
    if (applied) {
      if (nextName !== named) this.#apply({ kind, name: nextName });
      else {
        this.chosen = {};
        void this.#readForm("");
      }
    }
    this.#refocusBox();
  }

  /** After a sheet's save or remove and its presets reread, gives the box focus back unless
   * a menu, panel or sheet opened while the read was pending; that one keeps its focus. */
  #refocusBox(): void {
    void this.updateComplete.then(() => {
      if (this.menu === "" && !this.panel && this.sheet === null && this.childSheet === null) this.#box()?.focus();
    });
  }

  /** The first press asks. The next press takes the preset out through
   * `/api/preset-remove`. A table that changed on disk is `preset-changed`, with Reopen.
   * Taking out the applied preset takes it off the launch. */
  async #removeSheet(): Promise<void> {
    const sheet = this.sheet;
    if (sheet === null || sheet.creating || sheet.saving) return;
    if (!sheet.asking) {
      this.sheet = askRemove(sheet);
      return;
    }
    const body = presetRemove(sheet);
    if (body === null) return;
    const named = sheet.named;
    const kind = sheet.kind;
    const asked = this.#sheetAsked;
    this.sheet = { ...sheet, saving: true, asking: false };
    const answer = await api("launcher", "api/preset-remove", body);
    if (!this.#sheetStill(asked, kind, named) || this.sheet === null) return;
    const saved = answer.status === 200 ? parseSaved(answer.data) : null;
    const taken: Saved = saved ?? {
      refused: { code: "no-answer", row: null, problem: "the preset was not removed", hint: "try again" },
      rows: [], changed: false, preset: null, problems: [],
    };
    const next = applyAnswer(this.sheet, taken);
    if (next !== null) {
      this.sheet = next.asking ? { ...next, asking: false } : next;
      return;
    }
    const applied = sameChoice(this.preset, { kind, name: named });
    this.#closeSheet(false);
    await this.#readPresets();
    if (applied) this.#apply(NO_PRESET);
    this.#refocusBox();
  }

  /** Reads the preset again after `preset-changed` and lets go of the unsaved edits. */
  async #reopenSheet(): Promise<void> {
    const sheet = this.sheet;
    if (sheet === null) return;
    const named = sheet.named;
    const kind = sheet.kind;
    const asked = this.#sheetAsked;
    await this.#readPresets();
    if (!this.#sheetStill(asked, kind, named)) return;
    const preset = this.#presetOf({ kind, name: named });
    if (preset === null || this.sheet === null) {
      this.#sheetSay("no-preset", "that preset is no longer in the presets file", "close the sheet");
      return;
    }
    this.sheet = reopenSheet(this.sheet, preset);
    this.#focusSheet();
    void this.#loadSheet();
  }

  #sheet() {
    const sheet = this.sheet;
    if (sheet === null) return nothing;
    const finding = sheet.query.trim() !== "";
    const banner = bannerText(sheet);
    const blocks = finding ? nothing : sheetBlocks(sheet).map((block) => html`${this.#sheetGroup(block)}${
      block.key === "preset" ? this.#startCost(sheet) : nothing}`);
    return html`<aside class="panel" data-sheet tabindex="-1" aria-label=${sheetTitle(sheet)}>
      <div class="ph"><b>${sheetTitle(sheet)}</b><button type="button" class="close"
        @click=${() => this.#closeSheet()}>${CLOSE}</button></div>
      <p class="ssub">${sheetSub(sheet)}</p>
      <input class="pfind" type="text" aria-label="Find an option" placeholder="Find an option" autocomplete="off"
        spellcheck="false" .value=${sheet.query}
        @input=${(event: Event) => { if (this.sheet) this.sheet = setQuery(this.sheet, (event.target as HTMLInputElement).value); }}>
      ${banner === null ? nothing : html`<p class="pbanner" role="status" data-banner=${sheet.refusal?.code ?? ""}>${banner}${
        sheet.refusal?.code === CHANGED_CODE ? html`<button type="button" @click=${() => void this.#reopenSheet()}>${REOPEN}</button>` : nothing}</p>`}
      <div class="sheetbody">${finding ? this.#sheetFound(sheet) : html`${blocks}${this.#childrenGroup(sheet)}`}</div>
      <div class="sfoot">${sheet.creating ? nothing : html`<button type="button" data-act="remove"
        ?disabled=${sheet.saving} @click=${() => void this.#removeSheet()}>${REMOVE}</button>`}${
        sheet.asking ? html`<span class="askrm" role="status">${REMOVE_ASK}</span>` : nothing}<span class="grow"></span><button
        type="button" @click=${() => this.#closeSheet()}>${CANCEL}</button><button type="button" data-act="save"
        class=${canSave(sheet) ? "" : "wait"} ?disabled=${sheet.form === null || sheet.saving}
        @click=${() => void this.#saveSheet()}>${sheet.creating ? CREATE_PRESET : SAVE_PRESET}</button></div>
    </aside>`;
  }

  #sheetFound(sheet: Sheet) {
    const rows = sheetMatches(sheet, sheet.query);
    if (rows.length === 0) return html`<p class="none" role="status">${NO_MATCH}</p>`;
    return html`<div class="found">${rows.map((row) => row.name === START_TEXT_OFF
      ? this.#startCost(sheet, row) : this.#sheetLine(row))}</div>`;
  }

  /** At its start, under the Preset group once the form is in. The list it shows is the
   * one it tells back, and the launch is the sheet's. Clear drops that list. */
  #startCost(sheet: Sheet, line: SheetLine | null = null) {
    const counted = sheetCount(sheet);
    if (counted === null) return nothing;
    const field = sheet.fields.find((item) => item.name === START_TEXT_OFF);
    const label = field === undefined ? "Start texts left out" : rowLabel(field);
    const source = sourceLine(sheet, START_TEXT_OFF);
    const clear = sheetSource(sheet, START_TEXT_OFF) === "preset";
    const problem = problemText(sheet, START_TEXT_OFF);
    const where = line?.where ?? "";
    return html`<div class="prow" data-start-cost>
      ${where === "" ? nothing : html`<div class="at"><span>${where}</span></div>`}
      <moxi-launcher-start-cost .launch=${counted} .own=${startOff(sheet)} .disabled=${sheet.saving}
        @moxi-start-text-off=${(event: CustomEvent<StartTextOffChange>) => this.#toldStart(event)}></moxi-launcher-start-cost>
      ${source === null && !clear ? nothing : html`<div class="src" data-source=${START_TEXT_OFF}><span>${
        source ?? ""}</span>${clear ? html`<button type="button" aria-label=${`${CLEAR} ${label}`}
        ?disabled=${sheet.saving} @click=${() => this.#clearStart()}>${CLEAR}</button>` : nothing}</div>`}
      ${problem === null ? nothing : html`<p class="sprob" data-problem=${START_TEXT_OFF}>${problem}</p>`}
    </div>`;
  }

  /** The part told its list. The same list comes back as `own`, so it does not ask again. */
  #toldStart(event: CustomEvent<StartTextOffChange>): void {
    event.stopPropagation();
    const sheet = this.sheet;
    if (sheet === null || sheet.saving) return;
    this.sheet = takeStartOff(sheet, event.detail.off);
  }

  /** Clear under the part: the row goes, and so does a name that has no row. */
  #clearStart(): void {
    const sheet = this.sheet;
    if (sheet === null || sheet.saving) return;
    this.sheet = takeStartOff(sheet, null);
  }

  #sheetGroup(block: SheetBlock) {
    const sheet = this.sheet;
    if (sheet === null) return nothing;
    const open = sheet.opened.includes(block.key);
    return html`<button type="button" class="cat" data-group=${block.key} aria-expanded=${open ? "true" : "false"}
        @click=${() => { if (this.sheet) this.sheet = toggleOpen(this.sheet, block.key); }}><span><span class="ar"
        aria-hidden="true">${open ? "▾" : "▸"}</span><b>${block.title}</b></span><span class="sum">${
        open ? "" : this.#summary(block.words)}</span></button>
      ${open ? html`<div class="catbody" data-body=${block.key}>${block.subs.map((sub) => this.#sheetSub(block, sub))}</div>` : nothing}`;
  }

  /** Start from, on a new preset: the user's defaults, or another preset of the same kind. */
  #startFrom() {
    const sheet = this.sheet;
    if (sheet === null) return nothing;
    const options = this.presets.filter((preset) => preset.kind === sheet.kind);
    return html`<div class="prow" data-row="start_from"><label class="startfrom"><span>${START_FROM}</span> <select
      aria-label=${START_FROM} .value=${sheet.startFrom}
      @change=${(event: Event) => this.#pickStart((event.target as HTMLSelectElement).value)}><option value="">${
      YOUR_DEFAULTS}</option>${options.map((preset) => html`<option value=${`${preset.kind}.${preset.name}`}>${
      preset.name}</option>`)}</select></label></div>`;
  }

  /** A change of Start from drops the edits and reads that preset's own rows. */
  #pickStart(value: string): void {
    const sheet = this.sheet;
    if (sheet === null || !sheet.creating) return;
    const preset = this.presets.find((item) => item.kind === sheet.kind && `${item.kind}.${item.name}` === value) ?? null;
    this.sheet = setStart(sheet, preset);
    void this.#loadSheet("", false);
  }

  /** The names line of a project preset, saved or not, where projects is installed: the
   * project's lead and associated agents and the pattern's next name, from
   * `/api/agent-names`, each marked running, taken or next, then `…`; `from the project`
   * when the names come from a project projects knows. */
  #namesRow(names: SheetNames) {
    const shown = names.names.map((entry) => {
      const mark = nameMark(entry);
      return html`<span class="nw" data-state=${entry.state}>${entry.state === "next" ? html`<b>${entry.name}</b>` : entry.name}${
        mark === null ? nothing : ` (${mark})`}</span>, `;
    });
    return html`<div class="prow" data-row="names"><div class="kept"><span class="k">${NAMES_LABEL}</span> <span
      class="seq">${shown}${MORE_NAMES}</span></div>${names.project === null ? nothing : html`<div class="src" data-source="names"><span>${
      FROM_PROJECT}</span></div>`}</div>`;
  }

  /** The rows of a sheet group that have no subgroup. A project preset's names line sits
   * after Name and Project. A new preset's Preset group draws Start from after those.
   * One template whether the names have come or not, so the Name row keeps its element,
   * and with it the focus and caret, when the names line fills its slot. */
  #sheetLoose(block: SheetBlock, lines: readonly SheetLine[]) {
    const sheet = this.sheet;
    const lead = new Set(["name", "project", "home", "identity"]);
    const creating = sheet?.creating === true && block.key === "preset";
    const names = sheet !== null && block.key === "preset" && this.#withProjects
      ? sheetNames(sheet, this.sheetNamesRead) : null;
    const heads = lines.filter((line) => lead.has(line.name));
    const rest = lines.filter((line) => !lead.has(line.name));
    return html`<div class="loose">${heads.map((line) => this.#sheetLine(line))}${
      sheet !== null && names !== null ? this.#namesRow(names) : nothing}${
      creating ? this.#startFrom() : nothing}${rest.map((line) => this.#sheetLine(line))}</div>`;
  }

  /** A subgroup of the sheet. The rows with no subgroup are drawn under the group. */
  #sheetSub(block: SheetBlock, sub: SheetSub) {
    if (sub.name === "") return this.#sheetLoose(block, sub.lines);
    const sheet = this.sheet;
    if (sheet === null) return nothing;
    const key = `${block.key}/${sub.name}`;
    const open = sheet.opened.includes(key);
    return html`<button type="button" class="sub" data-sub=${key} aria-expanded=${open ? "true" : "false"}
        @click=${() => { if (this.sheet) this.sheet = toggleOpen(this.sheet, key); }}><span><span class="ar"
        aria-hidden="true">${open ? "▾" : "▸"}</span>${sub.name}</span><span class="sum">${
        open ? "" : this.#summary(sub.words)}</span></button>
      ${open ? html`<div class="subopen">${sub.lines.map((line) => this.#sheetLine(line))}</div>` : nothing}`;
  }

  /** One sheet row: a withheld text stays as words until Replace, and every other row is
   * the form renderer. The source sits under the row, with Clear where the preset sets it. */
  #sheetLine(line: SheetLine) {
    const problem = this.sheet === null ? null : problemText(this.sheet, line.name);
    const said = problem === null ? nothing : html`<p class="sprob" data-problem=${line.name}>${problem}</p>`;
    if (line.withheld) {
      return html`<div class="prow" data-row=${line.name}><div class="kept"><span class="k">${line.label}</span> ${
        INLINE_KEPT}<button type="button" @click=${() => this.#sheetReplace(line.name)}>${REPLACE}</button>${
        line.clear ? html`<button type="button" aria-label=${`${CLEAR} ${line.label}`}
          @click=${() => this.#sheetClear(line.name)}>${CLEAR}</button>` : nothing}</div>${said}</div>`;
    }
    const clear = line.clear ? html`<button type="button" aria-label=${`${CLEAR} ${line.label}`}
      @click=${() => this.#sheetClear(line.name)}>${CLEAR}</button>` : nothing;
    return html`<div class=${line.danger ? "prow dg" : "prow"} data-row=${line.name}>
      ${line.where === "" && !line.hidden ? nothing : html`<div class="at"><span>${line.where}</span>${
        line.hidden ? html`<span data-mark="hidden">${HIDDEN_FLAG}</span>` : nothing}</div>`}
      <moxi-ui-form mode="each" .fields=${[drawnField(line.field, line.value)]}
        @moxi-change=${(event: CustomEvent<FormChange>) => this.#sheetChanged(line.field, event)}></moxi-ui-form>
      ${line.sourceText === null && !line.clear ? nothing : html`<div class="src" data-source=${line.name}><span>${
        line.sourceText ?? ""}</span>${clear}</div>`}
      ${said}
    </div>`;
  }

  // --- child presets ---------------------------------------------------------------------------

  /** The child fields the open preset sheet's harness offers; null where it offers none. */
  #sheetChildFields(sheet: Sheet): ChildFields | null {
    return childFieldsFor(this.#catalog, sheetHarness(sheet));
  }

  /** The Children group of a seat or project sheet, while its harness offers child forms:
   * the problems a refused save met that no row draws, each attachment, `[defaults]`'s
   * first, then Attach child. */
  #childrenGroup(sheet: Sheet) {
    const child = this.#sheetChildFields(sheet);
    if (child === null) return nothing;
    const rows = attachmentRows(sheet, this.defaultChildren, this.childPresets, child);
    const choices = attachChoices(sheet, this.childPresets);
    return html`<section class="kidgroup" data-group="children" aria-label=${CHILDREN_GROUP}>
      <div class="cat"><span><b>${CHILDREN_GROUP}</b></span></div>
      ${attachmentProblems(sheet).map((line) => html`<p class="sprob" data-problem="children">${line}</p>`)}
      ${rows.map((row) => this.#attachmentRow(sheet, row, child))}
      ${choices.length === 0 ? nothing : html`<div class="prow"><label class="startfrom"><span>${ATTACH}</span><select
        aria-label=${ATTACH} @change=${(event: Event) => this.#attach(event.target as HTMLSelectElement)}><option value=""
        selected>${PICK_CHILD}</option>${choices.map((name) => html`<option value=${name}>${name}</option>`)}</select></label></div>`}
    </section>`;
  }

  #attach(select: HTMLSelectElement): void {
    const name = select.value;
    select.value = "";
    if (name !== "" && this.sheet !== null) this.sheet = attachChild(this.sheet, name);
  }

  /** One attachment: its name, where the child comes from and which layer attaches it, its
   * acts, the `--leave-out` that takes it out of one launch, and, for a child that reports
   * to its parent through comms, the callout with the seat's own Identity row. */
  #attachmentRow(sheet: Sheet, row: AttachmentRow, child: ChildFields) {
    const layer = row.layer === "defaults" ? INHERITED : row.overridden ? OVERRIDES_INHERITED : "";
    const note = identityNote(sheet, row, this.sheetNamesRead);
    const identity = row.needsIdentity ? identityLine(sheet) : null;
    const edit = (change: (now: Sheet) => Sheet) => () => { if (this.sheet !== null) this.sheet = change(this.sheet); };
    const acts = row.layer === "local"
      ? html`<button type="button" data-act="overrides" aria-expanded=${row.open ? "true" : "false"}
          aria-label=${`${OVERRIDES} ${row.name}`} @click=${edit((now) => toggleAttachment(now, row.name))}>${OVERRIDES}</button><button
          type="button" data-act="detach" aria-label=${`${DETACH} ${row.name}`}
          @click=${edit((now) => detachChild(now, row.name))}>${DETACH}</button>`
      : row.overridden ? nothing
      : html`<button type="button" data-act="override" aria-label=${`${OVERRIDE} ${row.name}`}
          @click=${edit((now) => attachChild(now, row.name))}>${OVERRIDE}</button>`;
    return html`<div class="prow kid" data-child=${row.name} data-layer=${row.layer}>
      <div class="kept"><b>${row.name}</b>${row.origin === "" ? nothing : html`<span class="k">${row.origin}</span>`}${
        layer === "" ? nothing : html`<span class="k" data-mark="layer">${layer}</span>`}<span class="grow"></span>${acts}</div>
      <div class="src"><code data-leave-out>${row.leaveOut}</code></div>
      ${row.needsIdentity ? html`<div class="callout" data-callout="identity"><p>${row.name} ${NEEDS_IDENTITY}.</p>${
        identity === null ? nothing : this.#sheetLine(identity)}${note === null ? nothing : html`<p
        class=${note === LAUNCH_REFUSES ? "sprob" : "k"} data-identity-note>${note}</p>`}</div>` : nothing}
      ${row.open ? this.#overrides(row, child) : nothing}
    </div>`;
  }

  /** A local attachment's override rows: the child's keys less `from`, the report's, and
   * the catalog rows its start mode takes, each with Clear while the attachment sets it. */
  #overrides(row: AttachmentRow, child: ChildFields) {
    const name = row.name;
    return html`<div class="subopen" data-overrides=${name}>${groupedRows(attachmentFields(row, this.childPresets, child),
      (field) => {
        const value = row.values[field.name] ?? null;
        const control = field.type === "enum"
          ? this.#childSelect(field, value, null, (picked) => {
            if (this.sheet !== null) this.sheet = pickAttachment(this.sheet, name, field, picked);
          })
          : html`<moxi-ui-form mode="each" .fields=${[drawnField(field, value)]}
              @moxi-change=${(event: CustomEvent<FormChange>) => {
                event.stopPropagation();
                if (this.sheet !== null) this.sheet = editAttachment(this.sheet, name, field, event.detail);
              }}></moxi-ui-form>`;
        return html`<div class="prow" data-row=${field.name}>${control}${isSet(value) ? html`<div class="src"><span>${
          SET_HERE}</span><button type="button" aria-label=${`${CLEAR} ${rowLabel(field)}`}
          @click=${() => { if (this.sheet !== null) this.sheet = clearAttachment(this.sheet, name, field.name); }}>${
          CLEAR}</button></div>` : nothing}</div>`;
      })}</div>`;
  }

  /** An enum row of a child form as a pick of its values, unset first: the shell's form can't
   * draw a value it can't take, so a value this launcher can't run yet is shown and can't be
   * picked. `fallback` is what unset takes. A row shown off (a key a fork leaves unused) is
   * drawn as the shell's form draws an off field: dimmed, its pick disabled, its note under it. */
  #childSelect(field: PanelField, value: FormValue, fallback: string | null, pick: (value: string) => void) {
    const shown = typeof value === "string" ? value : "";
    const choices = childChoices(field, fallback ?? (typeof field.default === "string" ? field.default : null));
    const label = rowLabel(field);
    const off = field.needs_absent === true;
    return html`<label class=${off ? "startfrom off" : "startfrom"} data-pick=${field.name}><span>${label}</span><select
      aria-label=${label} ?disabled=${off}
      @change=${(event: Event) => pick((event.target as HTMLSelectElement).value)}>${choices.map((choice) => html`<option
      value=${choice.value} ?disabled=${choice.disabled} ?selected=${choice.value === shown}>${choice.label}</option>`)}</select>${
      off && field.note ? html`<span class="off-line" data-off-note=${field.name}>${field.note}</span>` : nothing}</label>`;
  }

  /** `Child presets` at the line's right end, while `/api/presets` lists a child and the
   * harness offers child forms, and its palette while it is open. */
  #childTrigger() {
    if (this.childPresets.length === 0 || !childOffered(this.#catalog, this.harness)) return nothing;
    const open = this.menu === "children";
    return html`<span class="trig kids" data-item="child-presets"><span class=${open ? "anchor open" : "anchor"}><button
      type="button" class="pre" aria-haspopup="dialog" aria-expanded=${open ? "true" : "false"} ?disabled=${this.#onPast}
      @click=${() => this.#toggleChildPalette()}>${CHILD_PALETTE}<span class="v" aria-hidden="true">▾</span></button>${
      open ? this.#childPalette() : nothing}</span></span>`;
  }

  /** Opens the child palette, closing any other menu and either sheet, or closes it. */
  #toggleChildPalette(): void {
    if (this.sheet !== null) this.#closeSheet(false);
    this.childSheet = null;
    this.menu = this.menu === "children" ? "" : "children";
    if (this.menu !== "children") return;
    void this.#readPresets();
    void this.updateComplete.then(() => this.renderRoot.querySelector<HTMLElement>(".childpal button")?.focus());
  }

  /** Every child preset with where it comes from, the shipped one a user table replaces, its
   * base and how many tables attach it: `Edit` on the user's own, `Copy` and `Edit` on a
   * shipped one, then `+ New`. */
  #childPalette() {
    return html`<div class="menu pal childpal" data-menu="children" role="dialog" aria-label=${CHILD_PALETTE}>
      <div class="phd"><b>${CHILD_PALETTE}</b><span class="psub">${CHILD_PALETTE_SUB}</span><button type="button" class="close"
        @click=${this.#closePalette}>${CLOSE}</button></div>
      <div class="list" role="list" aria-label=${CHILD_PALETTE}>${this.childPresets.map((summary) => {
        const words = [summary.shadows === null ? "" : `${SHADOWS} ${summary.shadows}`,
                       summary.from === null ? "" : `from ${summary.from}`,
                       summary.attachments === 0 ? "" : `attached to ${summary.attachments}`].filter((word) => word !== "");
        const conflict = summary.origin.startsWith("conflict");
        const act = (word: string, mode: "copy" | "edit" | null) => html`<button type="button" class="tb"
          data-act=${word.toLowerCase()} aria-label=${`${word} ${summary.name}`}
          @click=${(event: Event) => { event.stopPropagation(); this.#openChildSheet(openChild(summary, mode)); }}>${word}</button>`;
        return html`<div class="pr" role="listitem" data-child=${summary.name} data-user=${summary.user ? "true" : "false"}><span
          class="tick" aria-hidden="true"></span><span class="nm">${summary.name}</span><span class="pj">${summary.origin}</span><span
          class="d">${words.join(" · ")}</span><span class="r"></span><span class="acts">${conflict ? nothing
          : summary.user ? act(EDIT, null) : html`${act(COPY, "copy")}${act(EDIT, "edit")}`}</span></div>`;
      })}</div>
      <div class="pfoot"><button type="button" class="anew" data-act="new"
        @click=${() => this.#openChildSheet(openNewChild())}>+ ${NEW_CHILD}</button></div>
    </div>`;
  }

  /** The child fields the child sheet draws: the generated block of the harness a launch with
   * no preset takes, the context a child no table attaches is checked in. */
  get #childFields(): ChildFields | null {
    return childFieldsFor(this.#catalog, this.#childHarness || this.harness);
  }

  /** Opens the side sheet on one child preset, in place of Options, a palette and the preset
   * sheet, and reads which harness a launch with no preset takes. */
  #openChildSheet(sheet: ChildSheet): void {
    this.menu = "";
    if (this.panel) {
      this.panel = false;
      this.query = "";
      this.draft = null;
      this.nameSaid = "";
    }
    if (this.sheet !== null) this.#closeSheet(false);
    this.#childAsked += 1;
    this.childSheet = sheet;
    void this.#readChildHarness();
    void this.updateComplete.then(() => this.renderRoot.querySelector<HTMLElement>("[data-sheet='child']")?.focus());
  }

  async #readChildHarness(): Promise<void> {
    const answer = await api("launcher", formPath(NO_PRESET, ""));
    const form = answer.status === 200 ? parseForm(answer.data) : null;
    if (form !== null && form.state !== "error" && form.harness !== this.#childHarness) {
      this.#childHarness = form.harness;
      this.requestUpdate();
    }
  }

  #closeChildSheet(focus = true): void {
    if (this.childSheet === null) return;
    this.#childAsked += 1;
    this.childSheet = null;
    if (focus) void this.updateComplete.then(() => this.#box()?.focus());
  }

  /** The problems `/api/presets` reports for the child the sheet opened on, then the last
   * save's refusal and problems, each once, in the page server's words. */
  #childProblems(sheet: ChildSheet): string[] {
    const lines = childProblemLines(sheet);
    if (sheet.named === "" || sheet.held === null) return lines;
    for (const problem of this.problems) {
      if (problem.child !== sheet.named) continue;
      const line = refusalNote(problem);
      if (!lines.includes(line)) lines.push(line);
    }
    return lines;
  }

  #childSheetView() {
    const sheet = this.childSheet;
    if (sheet === null) return nothing;
    const child = this.#childFields;
    const lines = child === null ? [] : childLines(sheet, this.childPresets, child);
    const problems = this.#childProblems(sheet);
    const naming = sheet.mode === "new" || sheet.mode === "copy";
    const able = child !== null && canSaveChild(sheet, this.childPresets, child);
    return html`<aside class="panel" data-sheet="child" tabindex="-1" aria-label=${childTitle(sheet)}>
      <div class="ph"><b>${childTitle(sheet)}</b><button type="button" class="close"
        @click=${() => this.#closeChildSheet()}>${CLOSE}</button></div>
      <p class="ssub">${childSub(sheet)}</p>
      ${problems.length === 0 ? nothing : html`<div class="pbanner" role="status" data-banner=${sheet.refusal?.code ?? ""}>${
        problems.map((line) => html`<p class="sprob" data-problem="child">${line}</p>`)}${sheet.refusal?.code === CHANGED_CODE
        ? html`<button type="button" @click=${() => void this.#reopenChild()}>${REOPEN}</button>` : nothing}</div>`}
      <div class="sheetbody"><div class="loose">${naming
        ? html`<div class="prow" data-row="preset-name"><moxi-ui-form mode="each" .fields=${[childNameField(sheet.name)]}
            @moxi-change=${(event: CustomEvent<FormChange>) => {
              event.stopPropagation();
              if (this.childSheet !== null) this.childSheet = editChildName(this.childSheet, String(event.detail.value ?? ""));
            }}></moxi-ui-form></div>`
        : html`<div class="prow" data-row="preset-name"><div class="kept"><span class="k">${NAME_WORD}</span> <b>${sheet.name}</b></div></div>`}${
        child === null ? html`<p class="none" role="status">${NO_CHILD_FORM}</p>`
        : groupedRows(lines.map((line) => line.field), (_field, at) => this.#childLine(lines[at]))}</div></div>
      <div class="sfoot">${sheet.held === null ? nothing : html`<button type="button" data-act="remove"
        ?disabled=${sheet.saving} @click=${() => void this.#removeChild()}>${REMOVE}</button>`}${
        sheet.asking ? html`<span class="askrm" role="status">${REMOVE_CHILD_ASK}</span>` : nothing}<span class="grow"></span><button
        type="button" @click=${() => this.#closeChildSheet()}>${CANCEL}</button><button type="button" data-act="save"
        class=${able ? "" : "wait"} ?disabled=${child === null || sheet.saving}
        @click=${() => void this.#saveChild()}>${childCreating(sheet) ? CREATE_CHILD : SAVE_CHILD}</button></div>
    </aside>`;
  }

  /** One row of the child sheet: an enum row, or `from`, as a pick; any other row by the
   * shell's form renderer. Under it where the value comes from, with Clear where the table
   * sets it, and a value this launcher can't run yet says so. */
  #childLine(line: ChildLine) {
    const field = line.field;
    const edit = (change: (now: ChildSheet) => ChildSheet) => {
      if (this.childSheet !== null) this.childSheet = change(this.childSheet);
    };
    const own = line.source === "table" ? line.value : null;
    const fallback = line.source === "table" ? null : typeof line.value === "string" ? line.value : null;
    const control = field.name === "from"
      ? this.#childSelect({ ...field, values: this.#fromChoices() }, own, null, (picked) => edit((now) => pickChild(now, field, picked)))
      : field.type === "enum"
      ? this.#childSelect(field, own, fallback, (picked) => edit((now) => pickChild(now, field, picked)))
      : html`<moxi-ui-form mode="each" .fields=${[drawnField(field, line.value)]}
          @moxi-change=${(event: CustomEvent<FormChange>) => {
            event.stopPropagation();
            edit((now) => editChild(now, field, event.detail, line.value));
          }}></moxi-ui-form>`;
    const source = line.sourceText ?? (line.source === "table" ? SET_HERE : "");
    return html`<div class="prow" data-row=${line.name} data-source-of=${line.source}>${control}${source === "" && !line.clear
      ? nothing : html`<div class="src" data-source=${line.name}><span>${source}</span>${line.clear ? html`<button type="button"
        aria-label=${`${CLEAR} ${line.label}`} @click=${() => edit((now) => clearChild(now, line.name))}>${CLEAR}</button>`
        : nothing}</div>`}${line.notYet ? html`<p class="sprob" data-not-yet=${line.name}>${String(line.value)}: ${NOT_YET}, ${
        NOT_YET_SAVE}</p>` : nothing}</div>`;
  }

  /** The children `from` may name: every other child a launch can name. */
  #fromChoices(): string[] {
    const named = this.childSheet?.named ?? "";
    return this.childPresets.filter((item) => item.name !== named && !item.origin.startsWith("conflict"))
      .map((item) => item.name);
  }

  /** The Name field's text, read from its control so a press that leaves the field sees what
   * was typed; null when the control is not drawn. */
  #typedChildName(): string | null {
    const form = this.renderRoot.querySelector("[data-sheet='child'] [data-row='preset-name'] moxi-ui-form");
    const input = form?.shadowRoot?.querySelector("input");
    return input === null || input === undefined ? null : input.value;
  }

  /** Writes the child sheet through `/api/child-preset`. An accepted save closes it and reads
   * the presets again; a refusal stays at the top of the sheet. */
  async #saveChild(): Promise<void> {
    let sheet = this.childSheet;
    const child = this.#childFields;
    if (sheet === null || child === null) return;
    const typed = this.#typedChildName();
    if (typed !== null && typed !== sheet.name) {
      sheet = editChildName(sheet, typed);
      this.childSheet = sheet;
    }
    const body = childSave(sheet, this.childPresets, child);
    if (body === null) return;
    const asked = this.#childAsked;
    this.childSheet = { ...sheet, saving: true };
    const answer = await api("launcher", "api/child-preset", body);
    if (asked !== this.#childAsked || this.childSheet === null) return;
    const next = applyChildAnswer(this.childSheet, savedOf(answer, "the child preset was not saved"));
    if (next !== null) {
      this.childSheet = next;
      return;
    }
    this.#closeChildSheet(false);
    await this.#readPresets();
    this.#refocusBox();
  }

  /** The first press asks; the next takes the user's table out through
   * `/api/child-preset-remove`, which shows the shipped child of the same name again. */
  async #removeChild(): Promise<void> {
    const sheet = this.childSheet;
    const keys = this.#catalog?.childKeys ?? null;
    if (sheet === null || keys === null || sheet.saving) return;
    if (!sheet.asking) {
      this.childSheet = { ...sheet, asking: true };
      return;
    }
    const body = childRemove(sheet, keys);
    if (body === null) return;
    const asked = this.#childAsked;
    this.childSheet = { ...sheet, saving: true, asking: false };
    const answer = await api("launcher", "api/child-preset-remove", body);
    if (asked !== this.#childAsked || this.childSheet === null) return;
    const next = applyChildAnswer(this.childSheet, savedOf(answer, "the child preset was not removed"));
    if (next !== null) {
      this.childSheet = next;
      return;
    }
    this.#closeChildSheet(false);
    await this.#readPresets();
    this.#refocusBox();
  }

  /** Reads the presets again after `preset-changed` and opens the child as it is now. */
  async #reopenChild(): Promise<void> {
    const sheet = this.childSheet;
    if (sheet === null) return;
    const asked = this.#childAsked;
    await this.#readPresets();
    if (asked !== this.#childAsked || this.childSheet === null) return;
    const summary = this.childPresets.find((item) => item.name === sheet.named && item.user);
    if (summary === undefined) {
      this.#closeChildSheet();
      return;
    }
    this.childSheet = openChild(summary);
  }

  // --- the session name ------------------------------------------------------------------------

  /** What the name is rendered for now: the seat applied, the place, and the model, the comms
   * name and scope and the agent role the form holds. */
  get #nameContext(): NameContext {
    const pick = this.pick;
    const set = this.set;
    return {
      seat: this.preset.kind === "seat" ? this.preset.name : "",
      project: pick?.kind === "project" ? pick.key : "",
      cwd: pick?.kind === "folder" ? pick.path : "",
      model: valueOf(this.fields, set, "model"),
      identity: this.#identity,
      scope: valueOf(this.fields, set, "scope"),
      agent: valueOf(this.fields, set, "agent"),
      harness: this.harness,
    };
  }

  /** Reads `/api/name` for `query`; only the latest read's answer is kept. */
  #readName(query: string): void {
    const asked = (this.#nameAsked += 1);
    this.#nameKey = query;
    void api("launcher", `api/name?${query}`).then((answer) => {
      if (asked !== this.#nameAsked) return;
      const why = answer.status === 0 ? "no answer from the shell" : `the launcher's page server answered ${answer.status}`;
      this.#namedFor = query;
      this.named = parseName(answer.status === 200 ? answer.data : null, why);
      if (this.#draftWaits) {
        this.#draftWaits = false;
        this.draft = draftOf(this.named, this.#nameContext.project);
      }
    });
  }

  /** The name typed over the template, or emptied to take it. */
  #typeName(field: PanelField, value: string): void {
    this.options = withOption(this.options, field, value === "" ? null : value, this.fields as PanelField[]);
  }

  /** Opens the editor on the template the name is rendered from, kept for the project the answer
   * names, else the line's; or closes it, and the title's popup with it while it is drawn there.
   * Pressed before the name is read, it opens once the read answers, so the editor never starts
   * from an empty template. */
  #toggleEditor(): void {
    this.nameSaid = "";
    if (this.titleOpen) {
      this.#closeTitle(true);
      return;
    }
    if (this.draft !== null || this.#draftWaits) {
      this.draft = null;
      this.#draftWaits = false;
      this.requestUpdate();
      return;
    }
    if (this.named === null) {
      this.#draftWaits = true;
      this.requestUpdate();
      return;
    }
    this.draft = draftOf(this.named, this.#nameContext.project);
  }

  /** An edit of the template being edited; it is rendered again unsaved. */
  #editTemplate(template: string): void {
    if (this.draft === null) return;
    this.draft = { ...this.draft, template };
    this.nameSaid = "";
  }

  /** The answer kept for the template being edited as it stands now; null while the read of
   * its latest edit has not answered, so an answer for an earlier edit is never saved. */
  get #namedNow(): Named | null {
    if (this.draft === null || this.#namedFor !== nameQuery(this.#nameContext, this.draft)) return null;
    return this.named;
  }

  /** Saves the template being edited through the shell's settings route, as the answer read
   * for it as it stands now holds it; the name is read again once it is written. A save the
   * shell refuses says why and keeps the editor open. */
  async #saveTemplate(): Promise<void> {
    const save = this.#namedNow?.save ?? null;
    if (this.draft === null || save === null || this.saving) return;
    this.saving = true;
    const asked = this.#nameAsked;
    let said: string | null;
    try {
      said = saveSaid(await api("ui", "api/settings/set", saveBody(save)));
    } finally {
      this.saving = false;
    }
    if (!this.isConnected) return;
    if (said !== null) {
      this.nameSaid = said;
      return;
    }
    if (asked === this.#nameAsked) {
      this.named = null;
      this.#namedFor = null;
    }
    this.draft = null;
    this.nameSaid = "";
    this.#nameKey = null;
    if (this.titleOpen) this.#closeTitle(true);
  }

  // --- the title -------------------------------------------------------------------------------

  /** Whether the title is drawn: on a launch of the box's own, since neither a past session's
   * resume nor a cloud start sends a name, and on a form that has the name row once it is read. */
  get #titled(): boolean {
    if (this.#onPast || this.#cloud || this.unread !== "") return false;
    return this.fields.length === 0 || this.fields.some((field) => field.name === NAME_ROW);
  }

  /** The name row's value now, typed here or set by a preset or the user's defaults; "" for none. */
  get #typedNow(): string {
    if (!this.fields.some((field) => field.name === NAME_ROW)) return "";
    const value = valueNow(this.#nameField, this.#values);
    return typeof value === "string" ? value : "";
  }

  /** The title line, first in the box, and its popup while it is open. */
  #title() {
    if (!this.#titled) return nothing;
    const typed = this.#typedNow;
    const named = this.named;
    return titleLine({
      face: titleFace(typed, Object.keys(typedName(this.options)).length > 0, named),
      open: this.titleOpen,
      typed,
      placeholder: named?.name ?? "",
      body: this.titleOpen ? this.#titleBody(typed, named) : nothing,
      onToggle: () => this.#toggleTitle(),
      onType: (value) => this.#typeName(this.#nameField, value),
    });
  }

  /** What the title's popup holds under its field: the note, then the template's editor once
   * the name is read. A read that failed has no editor, only why. */
  #titleBody(typed: string, named: Named | null) {
    const editor = this.draft !== null ? this.#editor(this.draft) : nothing;
    if (typed !== "") return html`${this.#nameNote(typed, named)}${editor}`;
    if (named !== null && named.failed !== "") return this.#nameNote(typed, named);
    return editor;
  }

  /** Opens the title's popup with the editor in it, or closes both. */
  #toggleTitle(): void {
    if (this.titleOpen) {
      this.#closeTitle(false);
      return;
    }
    this.nameSaid = "";
    this.titleOpen = true;
    if (this.draft !== null || this.#draftWaits) return;
    if (this.named === null) {
      this.#draftWaits = true;
      this.requestUpdate();
    } else if (this.named.failed === "") {
      this.draft = draftOf(this.named, this.#nameContext.project);
    }
  }

  /** Closes the title's popup and the editor in it, unsaved; `focus` gives the focus back to
   * the title. */
  #closeTitle(focus: boolean): void {
    this.titleOpen = false;
    this.draft = null;
    this.#draftWaits = false;
    this.nameSaid = "";
    if (this.menu === "name-add" || this.menu === "name-date") this.menu = "";
    if (focus) {
      void this.updateComplete.then(() => this.renderRoot.querySelector<HTMLElement>("[data-title] .tface")?.focus());
    }
  }

  /** Reads the name again each minute while the title shows it, its template holds a date or
   * a time, and the page is shown; no timer otherwise. */
  #keepClock(): void {
    const ticking = this.isConnected && this.#titled && document.visibilityState === "visible"
      && this.named !== null && followsClock(this.named.template);
    if (!ticking) {
      this.#stopClock();
      return;
    }
    if (this.#clockTimer !== undefined) return;
    this.#clockTimer = setInterval(() => {
      this.#nameKey = null;
      this.requestUpdate();
    }, CLOCK_MS);
  }

  #stopClock(): void {
    clearInterval(this.#clockTimer);
    this.#clockTimer = undefined;
  }

  /** The session name: the name the launch takes, typed over or from its template, its caret
   * opening the editor, and under it whose template it is or that it was typed. */
  #nameRow(row: PanelRow, where: string) {
    const field = row.field;
    const value = valueNow(field, this.#values);
    const typed = typeof value === "string" ? value : "";
    const named = this.named;
    // One editor is drawn at a time: in the title's popup while it is open, else here.
    const open = this.draft !== null && !this.titleOpen;
    const expanded = open || (this.#draftWaits && !this.titleOpen);
    return html`<div class="prow" data-row=${row.name}>
      ${where === "" ? nothing : html`<div class="at"><span>${where}</span></div>`}
      <div class="lab" aria-hidden="true">${row.label}</div>
      <div class=${open ? "nfield on" : "nfield"}><input type="text" data-control=${row.name} aria-label=${row.label}
        autocomplete="off" spellcheck="false" .value=${typed} placeholder=${named?.name ?? ""}
        @input=${(event: Event) => this.#typeName(field, (event.target as HTMLInputElement).value)}><button
        type="button" aria-label="Edit the name template" aria-expanded=${expanded ? "true" : "false"}
        @click=${this.#toggleEditor}><span aria-hidden="true">▾</span></button></div>
      ${open ? this.#editor(this.draft as Draft) : this.#nameNote(typed, named)}
    </div>`;
  }

  /** The dim line under the name: typed, with `Use the template`; else whose template it is,
   * or why it can't be read. */
  #nameNote(typed: string, named: Named | null) {
    if (typed !== "") {
      const mine = Object.hasOwn(this.options, NAME_ROW);
      return html`<p class="tnote" data-note="typed">${mine ? TYPED : "Set by the preset or your defaults."} <button
        type="button" @click=${() => this.#typeName(this.#nameField, "")}>${USE_TEMPLATE}</button></p>`;
    }
    if (named === null) return nothing;
    if (named.failed !== "") return html`<p class="tnote" data-note="failed">The name can't be read: ${named.failed}.</p>`;
    if (named.refused !== null) {
      return html`<p class="tnote" data-note="refused">${named.refused.problem}. ${named.refused.hint}</p>`;
    }
    return html`<p class="tnote" data-note="template">${nameNote(named, this.#nameContext.project)}</p>`;
  }

  /** The account row as a picker of the form's accounts by name, its choice the account the
   * launch gets unless another is picked. */
  #accountRow(row: PanelRow, where: string) {
    const field = row.field;
    const choices = accountChoices(this.#form?.accounts ?? [], valueNow(field, this.#values), shownValue(field),
                                   this.signins);
    return html`<div class="prow" data-row=${row.name}>
      ${where === "" ? nothing : html`<div class="at"><span>${where}</span></div>`}
      <div class="lab" aria-hidden="true">${row.label}</div>
      <select class="pick" data-control=${row.name} aria-label=${row.label}
        @change=${(event: Event) => this.#pickAccount(field, choices, (event.target as HTMLSelectElement).value)}>
        ${choices.map((choice) => html`<option value=${choice.id} ?selected=${choice.picked}>${choice.label}</option>`)}
      </select>
    </div>`;
  }

  #pickAccount(field: PanelField, choices: AccountChoice[], id: string): void {
    this.#edited(field.name);
    this.options = pickAccount(this.options, field, choices, id, this.fields as PanelField[]);
  }

  /** Reads each account's sign-in state for the form's harness from `/api/accounts`. A page
   * server that doesn't answer it, or a harness with no accounts to pick, leaves none. */
  async #readSignins(): Promise<void> {
    const form = this.#form;
    if (form === null || form.accounts.length === 0) {
      this.signins = {};
      return;
    }
    const answer = await api("launcher", `api/accounts?harness=${encodeURIComponent(form.harness)}`);
    if (this.#form !== form) return;
    this.signins = answer.status === 200 ? parseSignins(answer.data) : {};
  }

  get #nameField(): PanelField {
    return this.fields.find((field) => field.name === NAME_ROW) as PanelField;
  }

  /** The template's editor: its pieces with the ones to add, the date's format, the template
   * as written, where it is kept, and `Cancel` and `Save template`. */
  #editor(draft: Draft) {
    const named = this.named;
    const project = draft.project;
    const date = dateFormat(draft.template);
    const adds = addList(this.fields, draft.template);
    const refused = named?.refused ?? null;
    const answered = this.#namedNow;
    const savable = !this.saving && answered !== null && answered.save !== null && answered.refused === null;
    const now = Date.now() / 1000;
    return html`<div class="tpl" data-editor>
      <div class="tl"><span class="k">${PIECES_WORD}</span><span class="toks">${tokens(draft.template).map((token, at) =>
        html`<button type="button" class="tok" aria-label=${`Take out ${token.piece}`}
          @click=${() => this.#editTemplate(withoutPiece(draft.template, at))}>${token.piece}</button>`)}${
        adds.length === 0 ? nothing : this.#nameMenu("name-add", html`${ADD}`, ADD, html`${adds.map((piece: Piece) =>
          html`<button type="button" class="row" data-piece=${piece} @click=${() => this.#pickName(withPiece(draft.template,
            piece))}><span class="name">${piece}</span></button>`)}`)}</span></div>
      ${date === null ? nothing : html`<div class="tl"><span class="k">${DATE_WORD}</span><span>${this.#nameMenu("name-date",
        html`${dateSample(date, times, now)}`, `${DATE_WORD} ${dateSample(date, times, now)}`, html`${DATE_FORMATS.map((format) =>
          html`<button type="button" class="row" data-format=${format} @click=${() => this.#pickName(withDate(draft.template,
            format))}><span class="name">${dateSample(format, times, now)}</span><span class="t">${format}</span></button>`)}`)}</span></div>`}
      <div class="tl"><span class="k">${WRITTEN}</span><input class="written" type="text" aria-label="The template as written"
        autocomplete="off" spellcheck="false" .value=${draft.template}
        @input=${(event: Event) => this.#editTemplate((event.target as HTMLInputElement).value)}></div>
      ${refused === null ? nothing : html`<p class="nref" data-refused>${refused.problem}. ${refused.hint}</p>`}
      ${keepShown(this.#withProjects, project) ? html`<div class="tl"><span class="k">${KEEP_FOR}</span><span class="tri"
        role="group" aria-label=${KEEP_FOR}>${([["project", project], ["global", EVERY_PROJECT]] as const).map(([keep, word]) =>
          html`<button type="button" class=${draft.keep === keep ? "s" : ""} aria-pressed=${draft.keep === keep ? "true" : "false"}
            @click=${() => { this.draft = { ...draft, keep }; this.nameSaid = ""; }}>${word}</button>`)}</span></div>` : nothing}
      ${this.nameSaid === "" ? nothing : html`<p class="nref" data-saved role="status">${this.nameSaid}</p>`}
      <div class="tl"><span></span><span class="btns"><button type="button" @click=${this.#toggleEditor}>${CANCEL}</button><button
        type="button" class="save" ?disabled=${!savable} @click=${() => void this.#saveTemplate()}>${SAVE}</button></span></div>
    </div>`;
  }

  /** One of the editor's two menus: its face, and its list while it is open. */
  #nameMenu(which: "name-add" | "name-date", face: TemplateResult, label: string, items: TemplateResult) {
    const open = this.menu === which;
    return html`<span class=${open ? "anchor open" : "anchor"}><button type="button" class=${which === "name-add" ? "pk d" : "pk"}
      aria-haspopup="true" aria-expanded=${open ? "true" : "false"} aria-label=${label}
      @click=${() => { this.menu = open ? "" : which; }}>${face}<span class="v" aria-hidden="true">▾</span></button>${
      open ? html`<div class="menu nmenu" data-menu=${which}>${items}</div>` : nothing}</span>`;
  }

  /** A piece added or a date's format picked in one of the editor's menus. */
  #pickName(template: string): void {
    this.menu = "";
    this.#editTemplate(template);
  }

  // --- recents ---------------------------------------------------------------------------------

  /** Reads the recent launches of what the line names, `query`; null names none. Only the latest
   * read's answer is kept, and one that fails leaves the list as it was. */
  #readRecents(query: string | null): void {
    const asked = (this.#recentsAsked += 1);
    if (query === null) {
      this.recents = [];
      return;
    }
    void api("launcher", `api/recents?${query}`).then((answer) => {
      const read = answer.status === 200 ? parseRecents(answer.data) : null;
      if (asked !== this.#recentsAsked || read === null) return;
      this.recents = read;
      if (this.pointed !== "" && !read.some((recent) => recent.id === this.pointed)) this.pointed = "";
    });
  }

  /** The pointer or the focus is on a recent: its card is read, unless the one held is for it,
   * fresh, and read with the default the button has now. */
  #point(recent: Recent): void {
    this.pointed = recent.id;
    if (this.targets === null) return;
    const card = this.card;
    if (card !== null && card.id === recent.id && Date.now() - card.at <= CARD_FRESH_MS
        && sameDefault(card.run, this.targets.default)) return;
    void this.#readCard(recent);
  }

  #unpoint(recent: Recent): void {
    if (this.pointed === recent.id) this.pointed = "";
  }

  /** Reads `/api/recent` for a recent with the button's default now; only the latest read's
   * answer is held. Null when there is no listing to take the default from. */
  async #readCard(recent: Recent): Promise<Card | null> {
    if (this.targets === null) return null;
    const asked = (this.#cardAsked += 1);
    const run = this.targets.default;
    const at = Date.now();
    const answer = await api("launcher", `api/recent?${recentQuery(recent.id, run)}`);
    const why = answer.status === 0 ? "no answer from the shell"
      : `the launcher's page server answered ${answer.status}`;
    const card: Card = { id: recent.id, answer: parseRecent(answer.status === 200 ? answer.data : null, why), run, at };
    if (asked === this.#cardAsked) this.card = card;
    return card;
  }

  /** A click on a recent: its request previewed and launched, or its command copied, where the
   * button's default places it. The card's answer is used when it is fresh and was read with
   * the default the button has now, else it is read again; a recent that can't run again
   * does nothing. */
  async #runAgain(recent: Recent): Promise<void> {
    if (inFlight(this.flight) || this.targets === null || this.#again) return;
    this.#again = true;
    let card = this.card;
    try {
      if (Date.now() - this.#targetsAt > TARGETS_FRESH_MS) await this.#readTargets();
      const run = (this.targets as Targets).default;
      if (card === null || card.id !== recent.id || Date.now() - card.at > CARD_FRESH_MS || !sameDefault(card.run, run)) {
        card = await this.#readCard(recent);
      }
    } finally {
      this.#again = false;
    }
    if (!this.isConnected || inFlight(this.flight) || card === null || card.answer.refused !== null) return;
    const mine = (this.#pressed += 1);
    this.#stopFollow();
    this.#sent = null;
    this.#sentOn = {};
    this.#sentName = {};
    this.#sentFile = null;
    this.#sentHandoff = null;
    this.menu = "";
    this.flight = PRESSED;
    await this.#send(mine, recentBody(card.answer.request), againRun(card.run, card.answer.request));
  }

  /** `Run again` and the recents under the box; absent with none. */
  #recentLine() {
    if (this.recents.length === 0) return nothing;
    const now = Date.now() / 1000;
    return html`<div class="again" data-recents><span class="k">${RUN_AGAIN}</span> <span class="items">${
      this.recents.map((recent) => this.#recent(recent, now))}</span></div>`;
  }

  #recent(recent: Recent, now: number) {
    const on = this.pointed === recent.id;
    const card = on && this.card !== null && this.card.id === recent.id ? this.card : null;
    return html`<span class="rec" data-recent=${recent.id} @mouseenter=${() => this.#point(recent)}
      @mouseleave=${() => this.#unpoint(recent)}><button type="button" class=${on ? "on" : ""}
        aria-describedby=${card === null ? nothing : CARD_ID} @focus=${() => this.#point(recent)}
        @blur=${() => this.#unpoint(recent)} @click=${() => void this.#runAgain(recent)}><b>${recent.head}</b><span
        class="t">${placeTime(recent.at, times, now)}</span></button>${card === null ? nothing : this.#card(recent, card)}</span>`;
  }

  /** The card under a recent: what a click runs and where, then what the click does. A recent
   * that can't run again shows its head and when, and why. */
  #card(recent: Recent, card: Card) {
    const when = lastWhen(recent.at, times, Date.now() / 1000);
    const act = cardAct(card.answer, card.run, recent, this.targets);
    const answer = card.answer;
    const top = answer.refused === null ? this.#cardRuns(recent, answer.request, answer.shows, when)
      : html`<div class="r"><span class="q">${recent.head}</span><span>${when}</span></div>`;
    return html`<div class="card" id=${CARD_ID} role="tooltip" data-card=${recent.id}>${top}<hr>${act.runs
      ? html`<div class="r"><span class="act" data-act>${act.text}</span>${
        act.beside === "" ? nothing : html`<span data-beside>${act.beside}</span>`}</div>`
      : html`<p class="cant" data-act>${act.text}</p>`}</div>`;
  }

  /** What a recent runs, as its card and an earlier launch's address say it; `ran` where it
   * ran, its line left out when that is not known. */
  #cardRuns(ran: Ran | null, request: RecentRequest, shows: Shows, when: string) {
    const fields = fieldsFor(this.#catalog, shows.harness) as PanelField[];
    const posture = postureWords(shows, request, fields, this.#home);
    const place = placeWords(shows, this.pick, this.#home);
    const left = leftOutWords(shows, fields);
    const words = (lead: string, name: string, list: Word[]): TemplateResult | typeof nothing => list.length === 0 ? nothing
      : html`<p class="l" data-posture=${name}><span class="k">${lead}</span> ${list.map((word, at) =>
        html`${at === 0 ? "" : ", "}<b class=${word.danger ? "dg" : ""}>${word.text}</b>`)}</p>`;
    return html`${shows.prompt === null ? nothing : html`<p class="q" data-prompt>${shows.prompt}</p>`}
      <div class="r"><span data-runs>${runsWith(shows)}</span><span data-preset>${presetWords(request)}</span></div>
      ${ran === null ? nothing : html`<div class="r"><span data-ran>${ranWhere(ran)}</span><span>${when}</span></div>`}
      ${place === "" ? nothing : html`<p data-place>${place}</p>`}
      ${words(OFF_DEFAULTS, "off", posture.off)}${words(OWN_DEFAULTS, "own", posture.own)}
      ${left === null ? nothing : html`<p data-left-out>${left}</p>`}`;
  }

  // --- the button, its menu and the launch ---------------------------------------------------

  /** Reads where a launch may run. Only the latest read's answer is kept; one that fails
   * reads as no slots, unread where slots was there before. Done when the latest read
   * asked by then has been answered, so a caller never goes on with an older listing. */
  #readTargets(): Promise<void> {
    const asked = (this.#targetsAsked += 1);
    const at = Date.now();
    const read: Promise<void> = api("launcher", "api/targets").then((answer) => {
      if (asked !== this.#targetsAsked) return this.#targetsRead === read ? undefined : this.#targetsRead;
      this.targets = answer.status === 200 ? parseTargets(answer.data) : afterNoAnswer(this.targets);
      this.#targetsAt = answer.status === 200 && !this.targets.unread ? at : 0;
    });
    this.#targetsRead = read;
    return read;
  }

  #toggleRun(): void {
    this.menu = this.menu === "run" ? "" : "run";
    if (this.menu !== "run") return;
    void this.#readTargets();
    this.#readUnread();
  }

  #pickRun(run: Run): void {
    this.#launchOnce = null;
    this.picked = run;
    this.menu = "";
    // The panel's rows go with nothing to a cloud session; they are held for the next launch.
    if (run.target === "cloud" && this.panel) {
      this.panel = false;
      this.query = "";
      this.draft = null;
      this.nameSaid = "";
    }
    void this.updateComplete.then(() => this.renderRoot.querySelector<HTMLElement>(".go")?.focus());
  }

  /** Whether the button can start a launch: a place, the form for the applied preset, a
   * listing, and the last launch read and filled from are there, and the seat of a name it
   * filled has been looked for. Set to Cloud, a place and
   * the listing are enough, since a cloud start sends neither the form nor the fill, once
   * the Notes line, where there is one, has read its choices. */
  get #able(): boolean {
    if (this.#cloud) return this.ready && !this.#notesReading;
    if (this.#onAddressPreset && (this.#formIn || this.#form?.form_version === undefined)) return false;
    return this.ready && this.fields.length > 0 && this.targets !== null && sameChoice(this.#formChoice, this.preset)
      && this.#lastRead && this.#waiting === null && !this.#lineFilled;
  }

  /** Whether the preset named by the address is still the preset in the box. */
  get #onAddressPreset(): boolean {
    const address = this.#address;
    return (address?.state === "seat" && this.preset.kind === "seat"
         || address?.state === "preset" && this.preset.kind === "project") && this.preset.name === address.id;
  }

  /** A preset address asks for the numbered slot it shows. */
  #addressRun(run: Run): Run {
    return this.#onAddressPreset && run.target === "slot" && run.slot !== null ? { ...run, named: true } : run;
  }

  /** Launches the preset a row's `Launch` picked once the button can start it. It waits only
   * for the reads the pick started (the form, the last launch, the listing), never for the
   * user: with no place on the line, or once those reads end without a launch form, it lets go
   * and says why. Another pick, preset or place, and a launch under way, let go of it too. */
  #launchPicked(): void {
    const once = this.#launchOnce;
    if (once === null) return;
    if (!sameChoice(once, this.preset) || inFlight(this.flight)) {
      this.#launchOnce = null;
      return;
    }
    if (this.#able) {
      this.#launchOnce = null;
      void this.#press(true);
      return;
    }
    if (this.ready && (this.#formIn || !this.#lastRead || this.targets === null)) return;
    this.#launchOnce = null;
    this.flight = notLaunched(this.ready ? formUnread(this.unread) : NO_PLACE);
  }

  /** The active name relabel for the current project preset, harness and place the button
   * launches in, or null when none applies. */
  get #activeRelabel(): NameRelabel | null {
    const relabel = this.relabel;
    if (relabel === null || this.preset.kind !== "project" || this.#identity !== "") return null;
    const target = this.targets === null ? "" : runOf(this.targets, this.picked, this.#cloudWhy).target;
    return relabel.preset === this.preset.name && relabel.harness === this.harness && relabel.target === target
      ? relabel : null;
  }

  /** The comms name the button currently promises for an applied project preset, or null:
   * none after a preview that filled none. */
  get #buttonAgentName(): string | null {
    const relabel = this.#activeRelabel;
    return relabel !== null ? relabel.now : nextAgentName(this.agentNames, this.preset, this.#identity, this.fields);
  }

  /** The press: the preview, then the launch with its ticket or the command copied. With
   * `empty` the launch has an empty box: neither the box's text nor a brief file goes, and
   * both stay. */
  async #press(empty = false): Promise<void> {
    if (inFlight(this.flight) || !this.#able || this.targets === null) return;
    const mine = (this.#pressed += 1);
    this.#stopFollow();
    // What the button says at the press is what is sent, whatever a later read says.
    const shown = this.#addressRun(runOf(this.targets, this.picked, this.#cloudWhy));
    if (shown.target === "cloud") {
      await this.#startCloud(mine);
      return;
    }
    const expected = this.#buttonAgentName;
    this.relabel = null;
    const set = this.set;
    if (empty) {
      delete set.brief_file;
      set.brief = null;
    }
    const body = launchRequest(this.fields, this.#form, set, shown, this.baseFields, this.#formChoice,
                               Object.keys(this.#fill), sentRows(this.#inline));
    if (this.#onAddressPreset) body.form_version = this.#form?.form_version;
    // A brief file is the first turn in place of the box's text, which then stays.
    this.#sentFile = this.briefFile === "" || empty ? null : this.briefFile;
    this.#sent = this.#sentFile === null && !empty ? this.brief : null;
    this.#sentHandoff = this.handoff;
    this.#sentOn = turnedOn(this.fields as PanelField[], this.options);
    this.#sentName = typedName(this.options);
    this.menu = "";
    this.flight = PRESSED;
    let said = shown;
    if (this.#onAddressPreset || Date.now() - this.#targetsAt > TARGETS_FRESH_MS) {
      await this.#readTargets();
      if (mine !== this.#pressed) return;
      const now = runOf(this.targets, this.picked, this.#cloudWhy);
      if (body.form_version !== undefined && !sameDefault(shown, now)) {
        this.flight = notLaunched("Where it runs has changed. Review the box and press again.");
        return;
      }
      // A slot the launch does not ask for is named by the newest read.
      if (shown.target === "slot" && !shown.named && now.target === "slot" && !now.named) said = now;
    }
    await this.#send(mine, body, said, expected);
  }

  /** A press set to Cloud: the place, the box's text and the notes picks that differ from
   * cloud's default sent to `/api/cloud-start`, and its lines drawn. Nothing else the piece
   * holds is sent or let go of, and the box keeps its text. */
  async #startCloud(mine: number): Promise<void> {
    if (this.pick === null) return;
    const body = cloudRequest(this.pick, this.set, this.#notesSent);
    this.menu = "";
    this.flight = CLOUD_PRESSED;
    const answer = await api("launcher", "api/cloud-start", body);
    if (mine === this.#pressed) this.flight = cloudStarted(answer);
  }

  /** The preview of `body`, then the launch with its ticket, or its command copied; `said` is
   * where the lines say it runs. When a project preset launch promised `expected` and the
   * preview resolved another name, or none, the box does not launch and relabels the
   * button for a second press. */
  async #send(mine: number, body: LaunchBody, said: Run, expected: string | null = null): Promise<void> {
    const read = await api("launcher", "api/preview", body);
    if (mine !== this.#pressed) return;
    const preview = read.status === 200 ? parsePreview(read.data) : null;
    if (preview?.refused.some((refusal) => refusal.code === "resolution-changed")) {
      await this.#refreshLaunch(mine);
      return;
    }
    const answer = previewed(read);
    if (answer.next === "end") {
      this.flight = answer.flight;
      return;
    }
    const shifted = relabelOf(expected, answer.preview, this.#formChoice, this.agentNames);
    if (shifted !== null) {
      this.relabel = shifted;
      // With no name filled, the preview's warning says why.
      this.flight = shifted.now === null ? { ...IDLE, notes: answer.notes } : IDLE;
      void this.#readAgentNames();
      return;
    }
    if (answer.next === "copy") {
      await this.#copy(mine, answer.command, answer.notes);
      return;
    }
    const reply = await api("launcher", "api/launch", { ...launchBodyForPreview(body, answer.preview), ticket: answer.ticket });
    if (mine !== this.#pressed) return;
    const outcome = outcomeOf(reply);
    if (outcome.kind === "refused" && outcome.refusal.code === "resolution-changed") {
      await this.#refreshLaunch(mine);
      return;
    }
    const sent = launched(reply, said, answer.notes);
    if (sent.copy !== null) {
      await this.#copy(mine, sent.copy, answer.notes);
      return;
    }
    this.flight = sent.flight;
    this.#tellLaunched(sent.flight);
    if (following(this.flight)) this.#follow(mine);
  }

  /** Draws the current answer after a press met a different launch resolution. */
  async #refreshLaunch(mine: number): Promise<void> {
    this.#stopFollow();
    this.shown = null;
    if (this.#onAgain) {
      await this.#readTargets();
      await this.#readAgain();
    } else if (this.#onAddressPreset) {
      await this.#readPresets();
      if (mine !== this.#pressed || !this.isConnected) return;
      if (this.#onAddressPreset) {
        const preset = this.#presetOf(this.preset);
        const place = preset === null ? null : presetPlace(preset, this.#withProjects);
        if (place !== null && !this.#touched) this.pick = place;
        await this.#readForm(this.chosen.harness ? this.harness : "");
        if (this.preset.kind === "project") void this.#readAgentNames();
      }
    }
    if (mine === this.#pressed) this.flight = notLaunched("What will run has changed. Review the box and press again.");
  }

  /** Tells the page, with a `moxi-launcher-launched` event on the window, the request id of
   * a launch the launch log accepted, so Home's tool boxes mark its session `New`. */
  #tellLaunched(flight: Flight): void {
    if (flight.phase !== "starting" || flight.status === null) return;
    dispatchEvent(new CustomEvent("moxi-launcher-launched", { detail: { request_id: flight.status.request } }));
  }

  /** Copies a terminal launch's command, or shows it to copy by hand. Either way the
   * command is the launch: each value that can do harm it was built with, and a name typed
   * for it, is let go of, as a launch that started lets go of it, and so is a Clear of the
   * handoff made for it, so the form's handoff shows again. */
  async #copy(mine: number, command: string, notes: Line[]): Promise<void> {
    let done = true;
    try {
      await navigator.clipboard.writeText(command);
    } catch {
      done = false;
    }
    if (mine !== this.#pressed) return;
    this.flight = copied(command, done, notes);
    this.options = afterLaunch(this.options, { ...this.#sentOn, ...this.#sentName });
    this.#sentOn = {};
    this.#sentName = {};
    this.handoff = handoffAtCopy(this.handoff, this.#sentHandoff);
    this.#sentHandoff = null;
  }

  /** Reads the launch's status path now and then on a timer, until it ends. */
  #follow(mine: number): void {
    this.#followSince = Date.now();
    void this.#check(mine);
    this.#followTimer = setInterval(() => {
      if (Date.now() - this.#followSince > FOLLOW_FOR_MS) this.#landed(stopped(this.flight));
      else void this.#check(mine);
    }, FOLLOW_MS);
  }

  async #check(mine: number): Promise<void> {
    const status = this.flight.status;
    if (status === null || !following(this.flight)) return;
    const answer = await api("launcher", status.path);
    if (mine !== this.#pressed) return;
    const read = followedOf(answer);
    if (read.kind === "refused" && read.refusal.code === "resolution-changed") {
      this.flight = PRESSED;
      await this.#refreshLaunch(mine);
      return;
    }
    this.#landed(followed(this.flight, answer, times));
  }

  /** Takes the followed launch's or resume's next state. One that started empties the box,
   * unless its text was changed since the press, lets go of the brief file and of the handoff
   * set or cleared it was launched with, unless one was changed since, so the form's handoff
   * shows again, and lets go of each value that can do harm it was launched with and of a name
   * typed for it, unless its row was changed since the press. */
  #landed(next: Flight): void {
    if (next === this.flight) return;
    this.flight = next;
    if (!following(next)) {
      this.#stopFollow();
      // A resume address's session is read again once its resume has ended.
      if (this.#address?.state === "resume") void this.#readResume();
    }
    if (!next.started) return;
    if (this.#sent !== null && this.brief === this.#sent) this.brief = "";
    if (this.#sentFile !== null && this.briefFile === this.#sentFile) this.briefFile = "";
    this.#sentFile = null;
    this.handoff = handoffAtLaunch(this.handoff, this.#sentHandoff);
    this.#sentHandoff = null;
    this.options = afterLaunch(this.options, { ...this.#sentOn, ...this.#sentName });
    this.#sentOn = {};
    this.#sentName = {};
    void this.#readAgentNames();
  }

  #stopFollow(): void {
    clearInterval(this.#followTimer);
    this.#followTimer = undefined;
  }

  /** An edit of the box. The lines of a launch that has ended go with it, and so does a row's
   * `Launch` still waiting for its form. */
  #edit(text: string): void {
    this.brief = text;
    this.#launchOnce = null;
    const next = edited(this.flight);
    if (next !== this.flight) {
      this.flight = next;
      this.#stopFollow();
      this.#pressed += 1;
    }
  }

  /** Whether a resume address or an earlier launch's address opened the box. A resume's
   * press sends only the session and the box's text, and a run again's that launch's own
   * request, so the place and Options are off. */
  get #onPast(): boolean {
    return this.#address?.state === "resume" || this.#onAgain;
  }

  /** Whether an earlier launch's address opened the box: its press sends nothing from it. */
  get #onAgain(): boolean {
    return this.#address?.state === "again";
  }

  /** The line in the box that names the session a resume address is on, or the launch an
   * earlier launch's address is on: what launcher's entry says of it once read, its id
   * until then or without one. */
  #pastLine() {
    const address = this.#address;
    if (address === null || !this.#onPast) return nothing;
    const past = address.state === "resume" ? this.#resume : this.#againPast;
    const text = pastLine(address.id, past, { projects: this.#withProjects, home: this.#home, times, now: Date.now() / 1000 });
    return html`<p class="past" data-line="past"><span class="k">${address.state === "resume" ? PAST_LABEL : RUN_AGAIN}</span><span
      class="f">${text}</span></p>`;
  }

  /** What a press on an earlier launch's address runs, above the button, in the words a
   * recent's card under the box has; or why it can't run again. Nothing until it is read. */
  #againPart() {
    const held = this.againCard;
    if (!this.#onAgain || held === null) return nothing;
    const answer = held.answer;
    if (answer.refused !== null) {
      const act = cardAct(answer, held.run, { target: "", slot: null }, this.targets);
      return html`<div class="runs" data-again><p class="cant" data-act>${act.text}</p></div>`;
    }
    const past = this.#againPast;
    const ran = past === null ? null : pastRan(past);
    const when = past === null ? "" : lastWhen(past.created_at, times, Date.now() / 1000);
    return html`<div class="runs" data-again>${this.#cardRuns(ran, answer.request, answer.shows, when)}</div>`;
  }

  /** The line in the box when its address can't be followed: what it names is not there,
   * or the presets could not be read. */
  #addressLine() {
    const note = this.#addressNote;
    return note === null ? nothing : html`<p class="past" data-line="address"><span class="f">${note}</span></p>`;
  }

  /** The line under the box while a resume address has nothing it can resume. */
  #resumeNote() {
    if (this.#address?.state !== "resume" || !this.#resumeRead) return nothing;
    const past = this.#resume;
    if (past === null) return html`<p class="nref" data-line="resume">${NOTHING_TO_RESUME}</p>`;
    if (past.resumable) return nothing;
    const why = [past.why, past.hint].filter((part) => part).join(". ");
    return why === "" ? nothing : html`<p class="nref" data-line="resume">${why}</p>`;
  }

  /** The split button at the right of the box's last line: the act, and a caret that opens
   * where it runs. Until the listing is read it says `Launch` and is off. On a resume
   * address it resumes that session and has no caret: the resume runs where the session ran. */
  #button() {
    if (this.#address?.state === "resume") return this.#resumeButton();
    if (this.#onAgain) return this.#againButton();
    const busy = inFlight(this.flight);
    const run = this.targets === null ? null : runOf(this.targets, this.picked, this.#cloudWhy);
    const open = this.menu === "run" && this.targets !== null && run !== null;
    const relabel = this.#activeRelabel;
    const agentName = this.#buttonAgentName;
    return html`<span class="split"><button type="button" class="go" data-target=${run?.target ?? nothing}
        ?disabled=${busy || !this.#able} @click=${() => void this.#press()}>${
        busy ? STARTING : run === null ? "Launch" : buttonWords(run, agentName, relabel?.was ?? null, relabel?.taken ?? true)}</button><span
      class=${open ? "anchor open" : "anchor"}><button type="button" class="more" aria-label="Where it runs"
        aria-haspopup="true" aria-expanded=${open ? "true" : "false"} ?disabled=${busy || this.targets === null}
        @click=${this.#toggleRun}><span aria-hidden="true">▾</span></button>${
        open ? this.#runMenu(this.targets as Targets, run as Run) : nothing}</span></span>`;
  }

  /** The resume address's button. Off until that session is read and can be resumed, and
   * nothing is sent until it is pressed. */
  #resumeButton() {
    const past = this.#resume;
    const busy = inFlight(this.flight);
    const words = past === null ? "Resume" : resumeWords(past.target, past.slot);
    const able = this.#resumeRead && past !== null && past.resumable && !busy;
    return html`<span class="split"><button type="button" class="go" data-act="resume"
      ?disabled=${!able} @click=${() => { if (past !== null) void this.#pressResume(past); }}>${
      busy ? RESUMING : words}</button></span>`;
  }

  /** The button on an earlier launch's address: where a press runs it, with no caret. Off
   * until the listing and `/api/recent` have answered, and while that launch can't run again. */
  #againButton() {
    const held = this.againCard;
    const busy = inFlight(this.flight);
    const request = held?.answer.request ?? null;
    const words = held === null || request === null ? RUN_AGAIN : againWords(againRun(held.run, request));
    const able = !busy && this.targets !== null && held?.answer.refused === null && held.answer.resolution !== undefined;
    return html`<span class="split"><button type="button" class="go" data-act="again"
      ?disabled=${!able} @click=${() => { if (held !== null) void this.#pressAgain(held); }}>${busy ? STARTING : words}</button></span>`;
  }

  #runMenu(targets: Targets, run: Run) {
    const menu = runMenu(targets, run, times, this.#cloudWhy, this.#form !== null && acpOffered(this.#form.modes));
    return html`<div class="menu run" data-menu="run">
      ${menu.slots.map((row) => this.#runRow(row))}
      ${menu.slots.length > 0 ? html`<hr>` : nothing}
      ${menu.others.map((row) => this.#runRow(row))}
      <hr>${this.#previewRow(run)}
    </div>`;
  }

  /** The menu's last entry, `Preview`, drawn dim while the button can't launch. */
  #previewRow(run: Run) {
    const entry = previewEntry(run);
    const inner = html`<span aria-hidden="true"></span><span>${entry.lead}</span><span class="d">${entry.words}</span>`;
    if (!entry.able || !this.#able) return html`<div class="row taken" data-act="preview">${inner}</div>`;
    return html`<button type="button" class="row" data-act="preview" @click=${() => void this.#preview(run)}>${inner}</button>`;
  }

  #runRow(row: RunRow) {
    const inner = html`<span aria-hidden="true">${row.current ? "✓" : ""}</span><span>${row.lead}</span><span
      class="d">${row.words}</span>`;
    const pick = row.run;
    if (pick === null) return html`<div class="row taken" data-run=${row.lead}>${inner}</div>`;
    return html`<button type="button" class="row" data-run=${row.lead}
      data-current=${row.current ? "true" : "false"} @click=${() => this.#pickRun(pick)}>${inner}</button>`;
  }

  /** The request the button would send for `run`, the brief kept as the line under the box
   * says. */
  #request(run: Run): LaunchBody {
    const body = launchRequest(this.fields, this.#form, this.set, this.#addressRun(run), this.baseFields, this.#formChoice,
                               Object.keys(this.#fill), sentRows(this.#inline));
    if (this.#onAddressPreset) body.form_version = this.#form?.form_version;
    if (this.leftOut.length > 0) body.leave_out = withChildLeaveOuts(body.leave_out, this.leftOut, this.#attached);
    return body;
  }

  /** The children the applied preset starts by its saved tables: `[defaults]`'s, then its own. */
  get #attached(): string[] {
    return presetChildren({ state: "up", detail: null, presets: this.presets, problems: [],
                            defaultChildren: this.defaultChildren }, this.preset);
  }

  /** `Leave out` beside a child in the preview, or `Put back` under it: the child is left
   * out of this launch alone, or put back, and the request is previewed again. */
  #leaveOutChild(name: string, run: Run): void {
    this.leftOut = toggleLeftOut(this.leftOut, name);
    void this.#preview(run);
  }

  /** `Preview` in the button's menu: the request the button would send to `run`, previewed,
   * and the answer drawn under the box. Like a press, it takes the lines of the last launch
   * away; a press or an edit after it takes the preview away. */
  async #preview(run: Run): Promise<void> {
    if (inFlight(this.flight) || !this.#able) return;
    const mine = (this.#pressed += 1);
    this.#stopFollow();
    this.menu = "";
    this.relabel = null;
    this.flight = IDLE;
    this.shown = null;
    this.previewSaid = PREVIEWING;
    this.#saidMine = mine;
    this.copiedShown = "";
    const body = this.#request(run);
    const answer = await api("launcher", "api/preview", body);
    if (mine !== this.#pressed) return;
    const preview = answer.status === 200 ? parsePreview(answer.data) : null;
    this.previewSaid = preview !== null ? "" : `The preview failed: ${unreadWhy(answer, null)}.`;
    this.shown = preview === null ? null : { preview, body, run, mine };
  }

  /** `Launch` under a preview: the request previewed, launched with its ticket, its lines
   * under the box as a press leaves them. */
  async #launchShown(): Promise<void> {
    const shown = this.shown;
    const ticket = shown?.preview.ticket ?? null;
    if (shown === null || ticket === null || inFlight(this.flight) || shown.mine !== this.#pressed) return;
    const mine = (this.#pressed += 1);
    this.#sentFile = this.briefFile === "" ? null : this.briefFile;
    this.#sent = this.#sentFile === null ? this.brief : null;
    this.#sentHandoff = this.handoff;
    this.#sentOn = turnedOn(this.fields as PanelField[], this.options);
    this.#sentName = typedName(this.options);
    this.flight = PRESSED;
    const notes = notesOf(shown.preview);
    const reply = await api("launcher", "api/launch", { ...launchBodyForPreview(shown.body, shown.preview), ticket });
    if (mine !== this.#pressed) return;
    const outcome = outcomeOf(reply);
    if (outcome.kind === "refused" && outcome.refusal.code === "resolution-changed") {
      await this.#refreshLaunch(mine);
      return;
    }
    const sent = launched(reply, shown.run, notes);
    if (sent.copy !== null) {
      await this.#copy(mine, sent.copy, notes);
      return;
    }
    this.flight = sent.flight;
    this.#tellLaunched(sent.flight);
    if (following(this.flight)) this.#follow(mine);
  }

  async #copyShown(command: string): Promise<void> {
    try {
      await navigator.clipboard.writeText(command);
      this.copiedShown = "preview";
    } catch {
      this.copiedShown = "!preview";
    }
  }

  /** The preview under the box, while it belongs to the latest press: `Launch` while it has
   * a ticket and the request is still the one previewed. */
  #previewPart() {
    const shown = this.shown;
    if (shown === null || shown.mine !== this.#pressed) {
      return this.previewSaid === "" || this.#saidMine !== this.#pressed ? nothing
        : html`<div class="shown"><p class=${this.previewSaid === PREVIEWING ? "dim" : "problem"}
          data-line=${this.previewSaid === PREVIEWING ? "previewing" : "preview-failed"}>${this.previewSaid}</p></div>`;
    }
    const stale = this.targets === null || JSON.stringify(this.#request(runOf(this.targets, this.picked, this.#cloudWhy)))
      !== JSON.stringify(shown.body);
    const left = leftChildren(this.leftOut, this.#attached);
    const listed = new Set((shown.preview.children ?? []).map((child) => child.name));
    const unlisted = this.#attached.filter((name) => !listed.has(name) && !left.includes(name));
    return html`<div class="shown">${previewView(shown.preview, {
      stale: stale ? PREVIEW_STALE : null, launching: inFlight(this.flight), onLaunch: () => void this.#launchShown(),
      copy: (command) => copyView(command, "preview", this.copiedShown, () => void this.#copyShown(command)),
      childAct: (child: PreviewChild) => this.#attached.includes(child.name) ? html`<button type="button" data-act="leave-out"
        aria-label=${`${LEAVE_OUT} ${child.name}`} @click=${() => this.#leaveOutChild(child.name, shown.run)}>${LEAVE_OUT}</button>`
        : nothing,
      childFoot: left.length + unlisted.length === 0 ? nothing : html`${unlisted.map((name) => html`<p class="dim"
        data-unlisted-child=${name}>${name}: ${NOT_LISTED} <code>${childLeaveOutFlag(name)}</code> <button type="button"
        data-act="leave-out" aria-label=${`${LEAVE_OUT} ${name}`} @click=${() => this.#leaveOutChild(name, shown.run)}>${
        LEAVE_OUT}</button></p>`)}${left.map((name) => html`<p class="dim" data-left-child=${name}>${name}: ${
        LEFT_OUT_HERE} <code>${childLeaveOutFlag(name)}</code> <button type="button" data-act="put-back"
        aria-label=${`${PUT_BACK} ${name}`} @click=${() => this.#leaveOutChild(name, shown.run)}>${PUT_BACK}</button></p>`)}`,
    }, times)}</div>`;
  }

  /** The brief the applied preset or `[defaults]` writes inline, as the line under the box
   * names it; null for none. */
  get #inline(): InlineBrief | null {
    if (!sameChoice(this.#formChoice, this.preset)) return null;
    return inlineBrief(this.#form, this.fields, this.preset, this.sendFor === choiceKey(this.preset), this.brief,
                       this.briefFile);
  }

  #briefLine() {
    const line = this.#inline;
    if (line === null) return nothing;
    return html`<div class="changed" data-line="inline-brief"><span>${line.text}</span><button type="button"
      data-act=${line.sending ? "dont-send" : "send-too"}
      @click=${() => { this.sendFor = line.sending ? null : choiceKey(this.preset); }}>${line.act}</button></div>`;
  }

  /** A line's text, with Home's Launches list a link to the launch's row where the line
   * names it, followed in place (`go`). */
  #words(line: Line) {
    const around = aroundLaunches(line);
    if (around === null || !line.request) return line.text;
    const address = launchAddress(line.request);
    return html`${around[0]}<a href=${address} @click=${(event: MouseEvent) => {
      if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      go({ module: "ui", route: address }, { navigate, setAddress });
    }}>${LAUNCHES_LIST}</a>${around[1]}`;
  }

  /** The lines under the box: the launch's, or why the launch form can't be read, then a
   * dim one while the slots can't be read. */
  #said() {
    const lines: Line[] = [...this.flight.lines, ...this.flight.notes];
    return html`<div class="said" role="status">${
      lines.length === 0 && this.unread !== ""
        ? html`<p data-line="unread">The launch form can't be read: ${this.unread}.</p>` : nothing}${
      lines.map((line) => html`<p class=${line.tone} data-line=${line.name}>${this.#words(line)}${
        line.link === undefined ? nothing : html`<a class="open" href=${line.link} target="_blank"
          rel="noopener noreferrer" data-link>${OPEN_SESSION}</a>`}</p>${
        line.command === undefined ? nothing : html`<code data-line="command">${line.command}</code>`}${
        line.link === undefined ? nothing : html`<code data-line="link">${line.link}</code>`}`)}${
      this.targets?.unread === true ? html`<p class="dim" data-line="slots-unread">${SLOTS_UNREAD}</p>` : nothing}</div>`;
  }
}

/** A save's or a removal's answer; a refusal of its own when the page server sent none. */
function savedOf(answer: ApiResult, problem: string): Saved {
  const saved = answer.status === 200 ? parseSaved(answer.data) : null;
  return saved ?? { refused: { code: "no-answer", row: null, problem, hint: "try again" }, rows: [], changed: false,
                    preset: null, problems: [] };
}

/** Whether a row of a child's form sets anything. */
function isSet(value: FormValue | undefined): boolean {
  if (value === undefined || value === null) return false;
  return Array.isArray(value) ? value.length > 0 : value !== "";
}

/** The child sheet's Name field, holding `name`. */
function childNameField(name: string): FieldDescriptor {
  return drawnField({ name: "preset-name", type: "string", label: NAME_WORD }, name);
}

/** A child form's rows drawn by `draw`, each run of one group under its title, the catalog
 * group's title where the panel names it. */
function groupedRows(fields: readonly PanelField[], draw: (field: PanelField, at: number) => unknown): unknown[] {
  const out: unknown[] = [];
  let group: string | null = null;
  fields.forEach((field, at) => {
    const now = field.group ?? "";
    if (now !== "" && now !== group) {
      const title = PANEL_GROUPS.find((shape) => shape.key === now)?.title ?? now;
      out.push(html`<p class="grp" data-heading=${now}>${title}</p>`);
    }
    group = now;
    out.push(draw(field, at));
  });
  return out;
}

/** Why a read of the launch form gave nothing to draw. */
function unreadWhy(answer: ApiResult, read: { detail: string | null } | null): string {
  if (answer.status === 0) return "no answer from the shell";
  if (answer.status !== 200) return `the launcher's page server answered ${answer.status}`;
  return read?.detail ?? "the launcher's page server sent something else";
}

if (!customElements.get(TAG)) customElements.define(TAG, LauncherPrompt);
