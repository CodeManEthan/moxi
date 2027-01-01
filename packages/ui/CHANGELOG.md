# Changelog

## Unreleased

- In a `.moxi-box` the kit rounds a table's last child at the bottom, so an open or
  tinted last row keeps the box's rounded bottom corners.
- `ui_render(..., fixed_text=True)` shoots a render test's page with fixed text,
  pytest's temp root as the run's temp folder, so two shot runs of one commit give the
  same pictures; it is off unless asked for, and Moxi's own render tests ask for it.
  `ui_render(..., clock_at=...)` fixes the shot's page clock at a time the test seeded
  its data from. The temp folder reads as one path of exactly 100 characters.
- `moxi ui shots --fixed-text`, and the test kit's `shoot_page(fixed_text=FixedText(...))`,
  write each well-formed time of day (`00:00 AM`, `00:00`), length (`00m`, `00h 00m`,
  `0000.0 ms`) and the run's temp folder in one fixed form just before each take, through
  open shadow roots, so two runs of one commit draw the same text. Both are off unless
  asked for; `NaN:NaN`, a raw ISO stamp and a time with `Z` still show.
- `ui_shells` stops the shells and page servers a test starts after its browser contexts
  close. Shells started during wider fixture setup stop at module teardown.
- For module authors: every test shell puts a `gh` signed in nowhere among its stand-ins,
  so no page server under it runs the machine's own `gh` or reaches GitHub; a test's own
  `gh` first on the PATH still wins. `GH_TOKEN`, `GITHUB_TOKEN` and their enterprise forms
  are left out of a test shell's environment, also when a test's `env` names them.
- The phone gateway no longer takes a devices file it can't read for an empty one. On
  Windows a read meets the file while a pairing, sign-in or revoke replaces it, and the
  2 s look then signed every phone out; the read is now tried again, the sessions are
  kept for up to 10 seconds while the file stays unread, and no pairing or sign-in is
  accepted until it can be read (a 503 with `{"reason": "unread"}`, said on the phone's
  page). The desk's list of phones, `moxi ui gateway devices` and `revoke`, and the
  doctor say the file can't be read instead of showing no devices.
- Module layout checks and `ui_render` require `allow_desk_line=True` to accept the phone's desk line.
- On the phone `Sign out` signs the phone out and goes to the sign-in page, or says under
  it why not. A session that ends while a page is open goes there too, past a page that
  holds; only the gateway's marked 403, a push stream refused with it or no key counts,
  and a 403 without the mark is one refused read, so the page stays.
- On the phone the band ends with `This phone is <name>`, the name the phone was paired
  under, and `Sign out`, its last stop for Tab.
- On the phone the shell mounts no side panel at any width, and Home counts what needs you
  for itself there.
- On the phone the band holds only the pages a paired phone reads (with the full install,
  Home, Sessions, Services and Modules), and another installed module's page says it
  opens at the desk, with a link to Home, in place of a page of failed reads.
- For module authors: a page component may carry `phone_needs`, the modules beside its own
  that its phone screen is made of; a list, even an empty one, says the page is a paired
  phone's. The Modules page's value gives each module's row `has_phone_page` and
  `has_phone_acts`, worked out from it and from what the gateway reaches, and ui's own
  page says `[]`.
- `moxi ui gateway enable` and `disable`, run by the operator at their own terminal, add and
  remove the `ui/gateway` tunnel entry in their own process: tunnel's lines, then one
  question; `disable` no longer asks a second time. Any other run still goes through `moxi
  tunnel add` or `moxi tunnel remove`, and the command exits with its code; `disable` with no
  terminal now runs the child too, where it printed the command and exited 0. A no to the
  add puts back the switch and the shell `enable` turned on itself; a plan tunnel changed
  after the answer is refused with exit 75 and asked nothing more; a run that isn't the
  operator's goes to the child whether or not it has a terminal, and the child's refusal is
  followed by the command for the operator; beside a tunnel without interface 2 the operator's
  removal goes through the child as before.
- The phone's offline page shows when Moxi last answered as a row between rules, the
  key on the left and the day and time on the right, and leaves the row out when it
  isn't known. The retry line sits close under `Try again`, and a last line says that
  nothing from Moxi is kept on the phone, so its pages show again when it answers.
- The phone's gate pages no longer carry the error colour: each says a problem in heavy
  words, and their shared sheet holds only the colours they draw.
- The phone's offline page has the gate pages' top line with `Offline` in place of a
  heading, and the title `Offline - Moxi`. It says `Can't reach the computer.` or `The
  computer answered, but Moxi didn't.` in heavy words, then the sentence for that case,
  which names the whole host and no tunnel provider, then when Moxi last answered, as
  `today` or `yesterday` and the time in the desk's zone and clock. A signed-in page's
  band says the same in one line. Like the other gate pages, it carries the default
  theme's background as a `theme-color` per scheme.
- Explain UI doctor warnings and failures in plain language, with a copyable command
  when it can run on its own. Describe the browser shell in Services.
- A phone removed at the desk sees `This phone was removed at the desk.` on the sign-in
  page before any tap when its cookie names a session the removal ended, and after its
  passkey's tap otherwise; a reload offers the sign-in again. Any other refused passkey
  shows `Moxi didn't take this phone's passkey.` with `Try again`, which fetches a new
  challenge. The signed-out page names the computer and says how long a sign-in lasts.
- The phone's pairing page checks its link as it opens, without spending it, and shows
  `This pairing link no longer works.` before a name is typed for a link that expired,
  was used, was reloaded or holds no code. The second step says the name it took and
  `Finish within two minutes.`; a refused finish, more than 20 phones, an empty name and
  a refused name each have their own words.
- The phone's pairing and sign-in pages have a top line with `Moxi` and the page's plain
  name in place of a heading, the title `<name> - Moxi`, one column at most 400 px wide and
  the accent only on the page's one button, and say a problem in heavy words. Each carries
  the default theme's background as a `theme-color` per scheme, and the gateway's shell
  document the colour of the theme it is drawn in. A 503, no answer and any other status
  each have the page's own words, naming the computer by its tailnet name's first label;
  no text from an answer is shown.
- Scale the full install's Settings timing limits by the machine's measured start of the
  core's CLI, at most to where a section that waits out its read's limit still fails.
- Drop the README's and the panels doc's word that no shipped module announces a pin
  kind: launcher and rounds announce theirs, and their pages place the control.
- Record the take count in the screenshot index when a shot needs more than two.
- Collect Settings timing marks in the browser from the start of navigation.
- Give step labels room below the selected marker's ring.
- Seed install-choice answers in one step when setting up Settings browser tests.
- Read all Settings sections in a single helper process on requests for the full list.
- For module authors: ui's interface 5 adds a job runner to the page library,
  `loopback.jobs`. A page's slow act runs on one thread apart from its request, the
  handler answers 202 at once, the status route reads the job's record as `running` and
  then `done`, `failed` or `refused`, and a second press of the same job runs nothing.
- On the gateway, the 403 the request check gives a request with no live session
  carries `Moxi-Refused: session`. The gateway's router takes that header out of every
  answer it sends, so a 403 with it always means the session is not live, and a 403
  without it is one refused read.
- The gateway answers `GET /gw/phone` with `{"name"}`, the name the phone whose session
  asks was paired under. It needs the cookie and the key, whether or not the phone's
  acts are mounted, and is a 403 once the device is revoked. The desk has no such path.
- The gateway's `POST /api/signin/begin` answers `ended` beside `options`: `"removed"`
  when the request's cookie names a session that ended because its phone was revoked,
  else null. The shell keeps that in memory only, so after a restart a revoked phone
  learns it from its passkey's sign-in. `SessionStore.end_owners` takes `on_dropped`,
  called with the `(id hash, owner)` pairs of the sessions it ended, and no longer
  counts a session already past its age or idle limit.
- A phone whose passkey was revoked is told so when it signs in: the gateway answers
  `POST /api/signin/finish` with a 403 and `{"reason": "removed"}`. It holds after a
  restart and for a revoke by `moxi ui gateway revoke`, because the gateway's device
  file now keeps the last 20 revoked devices in `removed`. Every other refused sign-in
  stays a 403 with no body.
- The gateway answers `POST /api/pair/check` with `{"code"}` in the body: `{"live"}`
  says whether a pairing code is unspent and unexpired. The check spends nothing, so
  the code still pairs afterwards. `Tickets.is_live` is the read behind it.
- Disable partial raster in the Chromium test browser so repeated shots of a still
  page match.
- Render tests keep a picture after two consecutive identical takes and fail if
  four takes produce no matching pair.
- Start each Chromium screenshot context with one shell load, after fixing its clock.
- For module authors: when a press of the Pages button misses during a layout check,
  the test kit lets the page settle and presses again if the band is still in the
  wrong state.
- The browser test kit checks an ellipsized or line-clamped element's own box against
  enclosing boxes when the element hides an allowed share of its text.

- The collapsed right side shows the first letter of each entry without an icon.
  Launch rows in the right feed shorten the description before the name and keep
  the harness mark at full size.

- On the right side, three or more count tiles keep their figures on one line and their
  captions on one line, and each label stays whole. A feed line's harness mark stays
  beside its title.

- Keep Home's parts in place when the shell's side panels appear or disappear, and keep
  the launch spot mounted when Home switches layouts.

- Settings shows settled install choices as switches you can change through Save. The
  review count covers choices still open, and the removal guard shows `suggested on`
  while it is settled off.
- Home's box paths use tilde escapes so addresses with spaces or punctuation work on a
  fresh load and reload. Malformed box addresses show "Nothing is here".
- More addresses open Home: `/m/ui/box/<state>/<id>` for the states `seat`, `preset`,
  `again`, `edit-seat`, `edit-preset` and `edit-helper`, and `/m/ui/box/new/project-preset`,
  `/m/ui/box/new/helper` and `/m/ui/box/new/helper/<id>`, beside `resume`, `name` and
  `project`. The shell names them Home and the launcher's box reads them; any other path
  under `box` is still not Home.
- A press in Home's Pinned list counts while the one before it is still being saved.
  Unpin, `Alt+Up`, `Alt+Down` and dragging a row run in the order they were pressed. A
  move uses the order as it stands when its turn comes, so `Alt+Down` three times moves
  a pin three places. A press for a pin that has gone is left out, and a refusal still
  shows its message while the presses after it go on.

- In a simulated small install, Could add uses the core catalogue to include hidden
  dependencies and leaves out the list when their requirements are unknown.

- The Modules page and Home's Health lead each problem with its module's sentence when it
  gives one, the detail moving under it, and draw the fix's words before its command, whose
  `Copy` takes the command alone; words with no command have nothing to copy. Installed
  shows each module's short line, with the whole summary in the opened row; a module with
  no page says on which installed page its work shows; and Could add says what else each
  install brings. `/api/checks` rows gain `problem`, `fix_words` and `fix_command` (null
  on the phone), `/api/modules` gains `short_summary` and `shown_on`, and `/api/catalogue`
  rows gain `brings`. A module or a kept run that gives none of these reads as before. ui
  declares its own short line.

- Panel keys leave typing to editors inside closed shadow roots when the host cannot
  take focus itself. `P` finds the focused row's own pin, including through a slot.
- Keys for Home's side panels: outside a text field, `[` opens or closes the left side,
  `]` the right, and `\` closes both or brings back what was open; `P`, with or without
  Shift, presses the focused row's `<moxi-ui-pin>`, or unpins a focused row of Pinned. A
  held key acts once, and none acts in an open modal dialog. They match the typed
  character, so AltGr and Option layouts work, and leave Ctrl (without AltGraph) and Meta
  to the browser. The toggles' tooltips name them. The new `ui` setting
  `panels.keys` (Panel keys, on) turns all four off; the document carries it as
  `data-panel-keys`, and a save sets it in the tab at once.
- A section announced while Home fills in joins the same wait. Once Home is filled, a new
  section takes its place when it reports, fails, or reaches the one-second limit.
- Home's desk shows its sections from the top down as they fill in, each once those above it
  have reported, or after a second, so a late answer no longer pushes a row away from under
  the pointer; and a press counts though the page moved its link or button before the release.
- Keep focus while moving pins or reading new strip reports, move focus to a nearby
  control when its pin disappears, and keep long strip labels within the window. Restore
  the Escape order for ordinary popovers over a side. A cancelled drag leaves the next
  click alone, and fractional pin counts are ignored.

- While a module announces a kind of pin, Home's left side opens with a Pinned section at
  its top: each pin's row drawn by its kind's block (`moxi-pin-state`), `Pin` and a finder
  that asks each kind what fits the text typed (`moxi-pin-options`), `Remove`, Alt+Up and
  Alt+Down or a drag to put the pins in another order, 12 rows before `Show all`, a line
  for a pins file that can't be read, and an item per pin on the closed side's strip with
  its state and count. The section hears `ui.pins` on the tab's one subscription; the
  phone reads the pins and changes none. The icon set gains `pin`. No shipped module
  announces a kind, so every page looks as it did.
- A Home fact may carry `yours: true` beside its `words`, to say the words are a need of
  the person's. Home hands it on with the words of the component whose words it hands, and
  leaves out any other value or a `yours` with no words.
- `/m/ui/client.js` defines `<moxi-ui-toggle>`, an on/off switch: the element is the
  switch, with its state, its name from `label` and one tab stop; `disabled` and
  `tone="danger"` as the Settings page drew them; a click, or Space or Enter once a press,
  sends `moxi-toggle-change` with `{on}`, and the page sets `on`. The Settings page draws a
  `bool` and each entry of a switch table as one, looking and working as before. The
  README's "The popover and the switch" has its attributes and its event.
- Pinning accepts long names and shortens their stored labels. The shell refuses invalid
  UTF-8 pin text, the control keeps newer updates over delayed act replies, and uncertain
  replies ask you to check the pin before retrying.
- A person can pin a thing from any page. The shell keeps the pins in `pins/pins.json` in
  its state directory, a declared store, reads them at `GET /m/ui/api/pins` and changes
  them with `POST /m/ui/api/pin` (`add`, `remove`, `move`), and sends them as the topic
  `ui.pins`; the phone reads them and changes none. A block may announce a kind of pin
  with `pin_kind`. `/m/ui/client.js` gains `pins`, `pin` and `unpin`, and defines
  `<moxi-ui-pin>`, the control a page puts in its rows. No shipped module announces a
  kind and no shipped page places the control, so every page looks as it did.
- The clipped-text check accounts for vertical scrolling inside a clipped container.
- Side panel blocks load when you open Home and disconnect when you leave it.
- Home's side panels stay off other modules' pages, giving those pages their full width.
- On Home's desk layout the column narrows to the room beside a main piece's side panel, so
  the panel covers none of it, and on the phone a `log` section's component is a row.
- Home reads up to 12 figures from a row's report, up from 6, so a tools section's job
  counts and per-tool counts all reach the count line; a fact still keeps 6.
- The Settings and Modules pages are drawn with the shared kit. Each has a page header with
  its title and a summary line of counts; the Modules page's checked time and Check again
  sit at the header's right. Settings lists its modules in two groups, Core and shell and
  Modules, with count chips and All changed at the foot; a module's settings are one box,
  each row its text and a 340 px control, a changed row edged in the text colour, More the
  box's foot, and the Save line held at the window's foot. Modules' Health shows failing
  checks as failure notices and warnings as waiting notices; Installed is one table whose
  rows open by their chevron, a plain mark before each state, columns left out in a
  narrow window and each row a card at a phone's width. The top line is 52 px tall (40 px
  at a phone's width) with its own bottom edge, each line under it shows one edge, and the
  band's current page is in the accent at 600 with an underline, each name keeping its
  width at 600 so the band wraps the same on every page.

## 0.2.10 (2026-12-24)

- In the gateway's audit log, the `summary` row that counts a day's last collapsed rows is
  written to that day's file. After midnight it went to the new day's file before.
- A module can fill Home's side panels. A block component that declares `panel`
  (`left` or `right`), with an `order` and an `icon`, is placed in that side. A right
  section sends `moxi-panel-feed`, and the right side shows its tile beside Waiting on
  you over one feed in time order: All, Needs you and Live, with runs of one kind in a
  minute folded to one line and `N new` while scrolled. Waiting on you shows the number
  Home's count line does, from one list the shell keeps, and names its parts by an
  item's new optional `noun`. `panels.open` now puts the focus inside the side's content.
- Home can show a collapsible panel at each side. Nothing is drawn until a section fills
  a side, so Home is unchanged until then. With one installed, each side opens and closes
  to a 44 px strip, the page area is the window less what the sides take, and
  `panels.shows` and `panels.open` in `/m/ui/client.js` report and open the right side.
- `moxi ui shots` runs git through the core. `--root` alone decides the repository it
  reads, not a `GIT_DIR` its caller had set, and a git that hangs ends the run after ten
  minutes with exit 1 and a line that says so.
- The second half of the kit. `<moxi-ui-row layout="table">` is a row of a dense table:
  the page's cells in a slot on the columns of `--moxi-row-columns`, a chevron that is the
  row's one control, the problem line under it, and a card at 720 px and under.
  `<moxi-ui-mark plain>` draws a state's shape alone before its word, and marks gain the
  row states `running`, `scheduled`, `idle`, `held` and `off`. New `<moxi-ui-empty>` and
  `<moxi-ui-notice>`, and `kitStyles`, a stylesheet for a page's header, sections, tables,
  chips, buttons, tiles and links. No page of Moxi's uses them yet.
- An icon whose name isn't in the set now takes no room in a flex or grid row either; it
  took the parent's gap before.
- Charts are drawn in six cool colours in every palette: `--moxi-series-1` to
  `--moxi-series-6` are now blues, violets and a pink, the same in each light set and in
  each dark set. Plain's series were greys, and midnight-neon's held its green and amber,
  which read as states. Each holds 3:1 on `--moxi-bg-raised`.
- `<moxi-ui-icon>`, a set of 24 small line glyphs in `currentColor`, with `chevron` for a
  disclosure, and `ICON_NAMES` in `/m/ui/client.js`.
- The theme gains sizes: `--moxi-font-size-xs`, `-lg`, `-xl` and `-figure`, the spacing
  scale `--moxi-space-1` to `--moxi-space-7`, `--moxi-page-width`, `--moxi-control-height`,
  `--moxi-row-height` and `--moxi-strip-width`. No token changes but the chart series.
- On a cold or loaded machine, the shell's first module listing no longer leaves every
  module's address answering 404 for minutes. Each `moxi modules --json` now has 30 s,
  not 10 s, until one has listed the modules; later ones keep 10 s. Until then a module's
  address answers 503 `{"error": "listing"}` with `Retry-After: 2`, and an address of no
  module answers 404 once there is a listing. For module authors: `TestShell.start` (and
  so `ui_shell`) waits until the shell has listed its modules without an error, and
  raises `ShellError` with that error when it hasn't in its `start_timeout`.
- For module authors: Home has a desk layout, drawn on the desk while an installed component
  declares `home_as: "tools"`: the title and a count line (`12 running · 6 need you · 2 jobs
  running, 110 waiting · 3 checks failing`), whose button opens the counted items in place,
  grouped by sender; then the main piece and the sections `agents`, `projects`, `tools` and
  `log`, each component drawing itself at the column's full width. Rows draw no line there
  and reach the page only through the count line. Without a `tools` component, and on the
  phone, Home is the rows as before. A row's report may carry `also` (`{text, href}`) and
  `unread: true`; `about` may be a list (`["session", "harness"]`) and is sent as a list in
  the modules list; a fact may carry `figures`, `work` and `since`, and a harness's facts
  gain `notes`, its items at `needs` 40 or more. A refused component's entry carries its
  `title` and `home_as`. The `needs-drawn` attribute is gone from the docs: no Home ever set
  it. See docs/home.md.
- The sign-in link `moxi ui open` makes works for 5 minutes, not 30 seconds, so a browser
  that starts cold, or a link from `--print` typed into another browser, gets there in
  time. It still works once, and an unused one is still removed once its time is over.
- For module authors: `ui_days` and `moxi_ui.testing.days` wait out a close midnight only
  as long as the test's pytest-timeout bound leaves room for, after half a minute kept for
  the test's own steps (`margin_for`), and two minutes at most as before. A test ended at
  60 s now waits at most 30 s; before, its wait of up to two minutes ran past its bound
  and ended its pytest-xdist worker. A `margin_s` given to `Days` or `wait_out_midnight`
  is kept as it is.
- A page server whose stop its watchdog has to end now waits for its last line, "the stop
  passed its exit deadline", until the exit deadline itself. Before, it waited only
  0.05 s, so on a loaded machine the process could end with exit 1 and no line saying
  why. It still ends by 2.5 s after the stop when stderr is stuck.
- `moxi ui gateway enable` turns the gateway on only for the operator at their own terminal,
  by the test `moxi config set` now takes before it turns a daemon on. From any other run (an
  agent's, one with no terminal, a window Moxi started) it changes nothing, says why, and
  exits 3; with the gateway on already it goes on as before. `disable` is open to every run.
- Settings turns a module's timer or daemon on only from a page signed in with `moxi ui
  open` at the operator's own terminal. From another page that one change is refused, with
  the core's reason; the rest of the save is made, and turning off works from every page.
- For module authors: `moxi_ui.testing.browser.fetch_read(route, **fetch_args)` is
  `route.fetch` for a read (GET or HEAD), sent again up to twice when its kept-alive
  connection is reset before any answer, as when the shell's listener closes it as idle
  just then. It refuses any other method, since an act goes out once.
- A press on a tab of a strip that goes down before a line drawn above the strip arrives,
  such as usage's band once its limits are read, and comes up after it, now selects the
  tab (or closes it, from its close button) when the pointer stayed where it went down.
  It did nothing before, since the tab had moved from under the pointer. A press dragged
  off the tab's place first still does nothing.
- `moxi ui shots` shoots a project's pages for `moxi rounds render` with no code of the
  project's: the tracked pages of a static site under `--site`, or the routes of the
  project's own server, started from the words after `--`. It serves them on the
  loopback, shoots them in Playwright's headless browser at the asked widths, and writes
  `index.json`. It needs the `testing` extra and `python -m playwright install chromium`.
  The README's "A generic shot runner" has the config line to copy.
- For module authors: `/m/ui/client.js` has `upload(module, path, file, onProgress)`,
  which sends a file to a page's upload route with the session key and
  `Content-Type: application/octet-stream`, reports the bytes sent as they go, and
  resolves as `api` does.
- The Modules page, at `/m/ui/modules`, replaces the modules view. Health leads: the
  failing checks and then the warnings, each with its module and its fix to copy, under
  Home's Health line, `checked <time>` and `Check again`. Then one row per installed
  module and the core, with its verdict from the kept run, failing modules first; opened,
  a row shows its checks with `Check <name>`, the checks not in use, ui's page servers,
  what it requires and what uses it, its page and settings, and its Components, whose
  `Show` places the blocks the modules view showed. Could add, folded and only when there
  is something, lists the catalogue's modules and the extras that aren't installed, each
  with its install line to copy. `modules/<name>`, `modules/<name>/checks`,
  `modules/<name>/components`, `modules/ui/servers` and `modules/add` open each piece, and
  the band holds Modules current on them. A check row a module marks with `needs` shows
  nowhere on the page. On the phone the page reads only, with no fix, `Copy`, links or
  Could add.
- `GET /m/ui/api/modules` and `ui.modules` carry the core's version as `core`, and each
  module's `requires`, `optional` (`{extra, sentence, installed}`) and `has_settings`.
- `GET /m/ui/api/catalogue`, not a gateway route: the local catalogue's modules, each
  with its summary, install line and state here. The shell reads it with `moxi modules
  --available --json` beside each read of the listing, never with `--refresh`; a failed
  read keeps the last good rows and is tried again as a failed listing is.
- `<moxi-ui-row>` takes `fact-strong`: the fact in the text colour at normal weight.
- For module authors: `TestShell(kept=…)`, and `kept` in `ui_shell_options`, writes a
  doctor run to ui's `checks.json` before the shell starts. `leave_out` also takes
  `<module>[<extra>]`, an extra that then reads not installed, and a module left out is
  left out of each module's `requires` and reads `absent` in the catalogue. A module's
  blocks are read on the Modules page at `modules/<module>/components`, under
  `moxi-ui-modules .blocks`, each in a `section[data-block=<module>.<name>]`.
- For module authors: the test kit's one sign-in opens no page, so on WebKit it no
  longer starts a module's page server while its sign-in context closes.
- A browser session opened from the operator's own terminal, and a phone paired from one,
  now carries that person mark. Module page servers can read it through ui interface 4's
  `person()`; the shell adds `X-Moxi-Person: 1` only to marked proxied requests and strips
  a browser-supplied copy. Settings passes a marked request to each of its own `moxi config`
  write children as `MOXI_UI_PERSON=1`; unmarked children carry no value.
- For module authors: every test shell puts a failing stand-in for every core harness
  program ahead of the machine's programs on `PATH`. A fake harness a test put first in
  its temporary files still wins. Page servers and commands they start can no longer
  reach a real harness merely because it is installed on the machine running the tests.
  `TestShell(without=…)`, and `without` in `ui_shell_options`, names harness programs the
  shell must not find: their stand-ins are left out, and so is every `PATH` directory that
  holds one.

## 0.2.9 (2026-12-18)

- A shell opened on a phone whose page another worker of the gateway controls
  now waits for the gateway's `/sw.js` to take the page before it loads anything, so the
  takeover's load of the page no longer cuts what the shell had started. While the
  browser's fetch of `/sw.js` goes unanswered, the page stays blank: it shows the header
  and an empty panel until the gateway answers.
- A panel whose script and the shell's check of that script were both dropped, as an
  update of the page's worker can do, is now tried once more in place of showing "No
  answer from the shell". Only if the second try fails too is the script checked again,
  and what that check finds is shown.
- For module authors: when the test kit replaces a browser that has died between tests,
  it now stops that browser's Playwright before starting the replacement. A failed
  browser call could leave Playwright's event loop marked as running, so stopping it
  tried to run the loop inside itself and left the dead connection in place for the
  next test.
- A page opened while the machine was busy no longer stays on "No module named ui". When
  the shell's first read of the modules ran past its 10 s limit, the page drew an empty
  list, and the shell read the modules again only when a later request asked for them,
  which a page showing that message never sends. A failed read now runs again when its
  wait is over, after 2 s and then twice as long each time, with no request needed; at
  the longest wait, 60 s, it still waits for a request as before.
- A tab no longer says this browser is signed out after another tab has signed it in
  again. A refusal that answered a key another sign-in had replaced since was sent, from
  the push stream or from a page's read, showed the signed-out notice, and it stayed. The
  shell's tab that holds the push stream now closes a stream sent with the old key when
  the new key is stored and opens it again with the new one. A refusal of the key stored
  now signs out as before.
- For module authors: on Windows, the test kit loads a page once more when its first
  load failed after Windows refused one of its requests for want of buffer space
  (`net::ERR_NO_BUFFER_SPACE`). That covers a signed-in context's first page, a sign-in
  and a phone's arrival on the shell's document; the kit runs that load's waits again
  from their start, once, and a `LoadAgainWarning` in the run's warnings summary names
  the test and the URL refused. Any other failure, any other system, and a second refusal
  fail as before. The product doesn't change.
- For module authors: a test that runs past a pytest-timeout bound of `method="thread"`
  in a pytest-xdist worker has its threads' stacks written to the worker's standard
  error, under a line naming the test and its bound, before pytest-timeout ends the
  worker. pytest-timeout's own copy goes to the worker's terminal, which a run under
  pytest-xdist never shows, so such a run printed only that the worker crashed. Under a
  debugger nothing is written and the worker isn't ended, as with pytest-timeout alone.
  With a pytest-timeout that lacks the internals this hands over to, pytest-timeout's own
  timer keeps the bound, and one warning per worker says so.
- The tab strip no longer fades its end edge in Safari when the last tab is in view.
  Safari gives the strip's scroll position and widths in whole pixels, so their rounding
  alone read as a pixel of tabs past the end. An edge now fades only with more than two
  pixels of tabs out of sight past it, at either end.
- In Safari, a tab the strip scrolls into view, by End or an arrow key or by being
  selected, now shows whole. Safari keeps a scroll position in whole pixels and dropped
  the fraction the strip asked for, which could leave under a pixel of the tab out of
  sight. The strip now scrolls to a whole pixel, rounded up to show a tab's end and down
  to show its start.
- The shell's line of install choices to review costs a page open a quarter of what it
  did, so the page waiting on it draws sooner on a busy machine. Opening a page read the
  review twice, because the push stream's first modules value, the same as the one just
  read, started a second read; a value the same as the one held no longer does. The
  review also reads every module with install questions in one `moxi config` process, not
  one each, side by side, and starts no other: a module whose read hangs or fails costs
  only its own choices, the others' still show, and the review ends at the one read's
  limit, even with every module hanging.
- Settings reads the listed modules' sections four at a time, not two, so the full list
  is read about a fifth sooner on Windows, where each read's `moxi config` process is
  slow to start, and about a quarter sooner on Linux. The install review reads them the
  same way.
- For module authors: a `ui_browser` whose browser has gone (it crashed, or something
  outside the run ended it) is launched again, with Playwright, before the next test that
  takes it. Before, Playwright's driver could close its whole connection when WebKit went
  during a call, and every later browser test of that pytest worker failed. A browser
  counts as gone once every process Playwright's driver started for it has exited, even
  while Playwright still reads it connected; one the fixtures ended at their 60 s bound
  stays.
- On macOS the shell takes the sockets launchd holds for it, which it refused before as
  not listening: it reads a passed socket through the core's `moxi.units.is_listener`.
- The gateway's worker loads each tab it takes again, when it first takes the tab and
  after an update. Safari answers a tab's first navigation after its worker changes from
  the browser's cache, without asking the worker, so a page another program on the port
  had cached for a year, at an address the tab opened before, could run once in the
  gateway's origin. A phone page open at that moment reloads once.
- For module authors: `moxi_ui.testing.phone.pair_page` returns once the gateway's worker
  has taken the page and loaded it again; pass `worker=False` for a context that blocks
  workers. `watch_loads(context)` and `loaded_by(page, script="/sw.js")` wait for a
  worker's load of a tab in a test of your own.
- For module authors: `moxi_ui.testing.phone.loaded_by` now waits through a worker's
  takeover one step at a time: installed and activated, then controlling the tab, then a
  load of the tab by it. The steps share the one 30 s bound it had, and a step already
  passed ends at once. A wait that runs out, or finds the worker gone from the
  registration before it loaded the tab, fails naming the step. The message also shows
  what the tab showed: the worker that loaded its document, its controller, the
  registration's workers, each takeover, and each load that began during the wait. Reading
  the tab for that message waits at most 3 s more (`LOAD_READ_MS`): a tab that doesn't
  answer, as Chromium's doesn't while a load of it is under way, fails saying so. Before,
  it failed with only Playwright's timeout.
- On a phone-width page, the shell's band now takes Option-Tab as it takes Tab. Safari on
  macOS walks links and buttons with Option-Tab, so a keyboard user there got the
  browser's page order in the band, not the band's own. Alt+Tab on Windows and Linux is
  the system's window switch and never reaches the page.
- For module authors: `moxi_ui.testing.browser.tab(page, back=False)` moves the focus by
  the key a keyboard user of the page's engine and system presses: Option-Tab in WebKit
  on macOS, whose plain Tab skips links and buttons, Tab elsewhere.
- For module authors: a `moxi-home-row` report may carry `items`, one per thing that
  needs the user (`key`, `title`, `words`, and optionally `needs`, `harness`,
  `harness_label`, `model`, `detail`, `href`), read only while the report's `needs` is
  above 0, and `figures`, up to six counts or meters (`label`, `value`, and optionally
  `unit`, `max`, `tick`, `harness`, `harness_label`). Home leaves out one that breaks its
  type and still draws every row from its `parts`. A row that draws its items declares the
  `needs-drawn` attribute. `docs/home.md` has the fields.
- For module authors: `home_as` takes `facts`, a component that draws nothing and reports
  facts about sessions or harnesses with a `moxi-home-facts` event, and a new field,
  `about` (`session` or `harness`), says what a facts component reports about and what a
  row component takes facts about. Home places each facts component hidden, merges their
  facts by key, the lower `order` winning, and sets them as the `facts` property of each
  row with the same `about`; a harness's facts also carry the figures that name it. The
  component check refuses another `about`, one on any other component, and a facts
  component without one, and the modules route and `ComponentInfo` carry `about`.
- Home's Health row sends two count figures, `failing` and `warnings`, once a run that
  worked is read.
- `/m/ui/client.js` defines `<moxi-ui-harness name label model size>`, the harness mark:
  two letters on a rounded square, in the harness's kind colour on a 10% tint for the
  five shipped harnesses, a monogram from the name alone in the dim colour for any other,
  `>_` for `command` and an outlined `*` for `any`. Its accessible name and tooltip are
  `<label> · <model>`. A shipped harness's colour reads `--moxi-harness-<name>` first, so
  a theme changes it in one line. `HarnessElement` is in `client.d.ts`, and the contrast
  test holds each kind colour at 4.5:1 on its tint in every colour set.
- The band of pages takes room under the top line while it is open, and the page moves
  down under it. It was a layer over the page, and its lower edge cut through whatever
  the page showed first, such as the Rounds page's `Go through in order`.
- For module authors: `shoot_page` and `read_clipped` in `moxi_ui.testing.browser` read
  the band of pages only once the page has drawn a frame. Called just after the viewport
  narrowed to a phone's width, they read the band still open from the wider width, so
  under load the band closed after the kit had read it and a shot named `shown` showed
  it hidden.
- For module authors: when one of `moxi_ui.testing`'s own calls to Playwright runs past its
  bound, the fixture now waits (up to `WAIT_S`) for the browser's processes it killed to
  end before the call fails or goes on. On Windows a killed process ends a moment after
  the kill, so a test that read the browser's processes as soon as the call failed could
  find them still running.
- The Settings page shows, beside a row it saved, the lines `moxi config set` gave about
  the module's units: a daemon's units applied, or a timer turned on whose unit is not
  written yet, with the `moxi install <module> --units-only` that writes it. A saved row
  had shown none of them.

- A page server's idle time now counts from when uvicorn has started serving, not from
  before it imports uvicorn. A start that took longer than the page's `idle_s`, as one
  that compiles uvicorn on a loaded machine can with a short test `--idle-s`, stopped
  the server as idle before it read the request that started it.
- The loopback server fills `platform` before uvicorn starts through the core's
  `moxi.paths.uname`, the same WMI-free read, in place of its own copy of it.
- For module authors: `moxi_ui.testing`'s phone bridge ends a connection on `cut` and
  `stop` on Windows too. A shutdown there doesn't end a read another thread is waiting
  in, so a connection whose browser side stayed open was never ended; its pumps now
  also look every 50 ms whether their sockets were ended.
- On Windows, a loopback connection whose own deadline ran out while the server was
  still to prove itself could raise "no answer to /api/prove within 1.0 s" rather than
  `TimeoutError`, since a timer there can fire a clock step before its time. The bound
  that applied is now read from the bounds themselves, on every system.
- On Windows, two sign-ins at the same moment could both spend one sign-in ticket or one
  phone pairing code, since Windows lets two holders of a file each delete it. A ticket's
  spend now takes turns with every other spend in the shell, on every system.
- For module authors: a test shell that a module- or session-scoped fixture starts through
  `ui_shells` (the `ui_shell` fixture among them) keeps the core's record of the
  terminal's environment under its own home, as it did before moxi-dev's test kit gave
  wider fixtures the run's environment; one a test starts still reads the test's.
  `TestShell` and `shell_env` take `anchor_at_home` for the same choice.
- For module authors, `ui_render(page, module=..., route=...)` is a render test's look at
  a page, in a test marked `render`: the clipped-text check in every run, and with
  `--ui-shots DIR` the page's shots for an agent to judge, at the widths of
  `--ui-shot-widths` and, in the dark colour scheme, `--ui-shot-dark-widths`, with the
  band shown, hidden and shown again, in up to three tiles, and a record per page,
  `<stem>.json`, holding its shots and what the clipped-text check found at each.
  `--ui-shot-pages` picks the pages. `read_clipped` returns what the clipped-text check
  finds without raising; `check_clipped` raises on it as before, and untoggled it names
  its read by the band's state as the page has it.
- The contract check (`ui_component_check`) no longer counts against a component a fetch
  another module's script in the page started while it was placed, such as comms' Home
  row reading `/m/comms/api/mail` every 30 s, which failed cache's check now and then.
  A fetch the component's own scripts or the shell's kit start still counts, and so does
  one from another module's element the component placed without `allow`.
- The modules view test reads its first boxes only once every block is placed and has its
  answer.
- For module authors, a page may declare an upload route, `Route(path, "upload", handler,
  upload_cap_bytes=..., upload_dir=...)`, whose body is a file. The base streams the body
  to a new owner-only file in a folder of that one name under the module's state
  directory, never holding it whole, and the handler gets it as `call.upload` (an
  `Upload` with `path` and `size_bytes`). The cap is required and has no 1 MiB ceiling; a
  body past it is a 413. A refused body, a client gone mid-body, a short body and a
  handler that raises leave no file. The request carries `Content-Type:
  application/octet-stream`, and an upload route is never reached through the gateway.
  The shell's proxy sends it as an act, its body streamed. The export carries
  `upload_cap_bytes`, and `gate_matrix` sends upload routes their refusals.
- The Settings page opens each module's pane with its install choices, the questions
  `moxi install` asks once per machine (`install` on a key of `moxi config <module> show
  --json`), under `Install choices`: each with its question; an answered one is the key's
  own row, saved like any key; an unanswered one shows On and Off with the module's
  suggested answer selected and `Confirm`, which runs `moxi config answer --by ui` through
  the new `POST /api/settings/answer`. Nothing is written for a choice until Confirm, and
  an answer that can hurt asks first with the confirm Save shows for the same change. The
  choices leave the pane's other rows. A key set in the config file by hand counts as
  answered.
- The shell shows one line before the page at the desk while any module has an unanswered
  install choice: `N install choices to review`, linking to the Settings page's first
  module holding one. The line follows the pages band when it is shown. The new
  `GET /api/settings/review` counts again after an answer or a save on the Settings page,
  when the modules change and when the
  browser signs in again, and goes when none is left. A page opened or drawn anew while
  a count is out, from a link, Back or Forward too, waits for that count, so the line's
  arrival never moves it.
- `check_component` and `check_width` place a component only once the page has settled
  (`settled`): the shell draws a page opened anew only once the install choices' count is
  in, and that draw would take a host placed before it out of the panel.
- The band of pages is shown by default wider than a phone (above 720 px), and stays
  shown across a pick, Escape, a click on the page and a focus moving away. The page's
  name in the top line hides it and shows it again, and the browser keeps that choice
  (`localStorage` item `moxi-ui-band`) across moves and reloads. At a phone's width it
  starts hidden on every page, opens from the page's name and hides again on a pick, and
  nothing is kept; there it still closes on Escape, a click outside and a focus moving
  away, quiets the list keys while open, and keeps Tab in the order it is seen. Wider
  than a phone the list keys stay with the page, and Tab walks the band in the document's
  order, after the top line.
- The band of pages takes room under the top line while it is shown, at every width, and
  the page moves down under it. It was a layer over the page, and its lower edge cut
  through whatever the page showed first, such as the Rounds page's `Go through in
  order`.
- `moxi_ui.testing.browser.check_clipped`, the clipped-text check, and its fixture
  `ui_clip_check`: at 1280, 1440, 1920 and 390 px, with the band of pages hidden, shown,
  hidden again and shown again, no text or control is cut off by a box that clips it,
  runs past the page's edge, or sits under a layer of the page's layout. An ellipsis or
  line clamp that hides a quarter of its text or less, and a deliberate overlay (a
  dropdown, popover, dialog, sheet or toast), pass.

- The kit's surfaces and tabs draw their edges: cards, the pages band, page-server boxes
  and the desktop reading pane use `--moxi-border-strong`; rows, list dividers, tags,
  badges, switches, toasts, inline Markdown code and Settings' pick selects and grid
  tables draw 1 px `--moxi-border` edges; and each tab is edged top, left and right with
  the selected tab open onto its view.
- `<moxi-ui-meter>`'s `tick` takes several numbers, separated by commas or spaces, and
  draws a tick for each on the bar's scale, such as the marks a context passes on its way
  to the window. One number draws one tick, as before.
- The band of pages opened at a phone's width closes on a focus outside the top line and
  the band only when a person's key or press moved that focus. A page that focuses itself
  as it arrives, such as Home's launch box taking the caret, no longer closes a band
  opened in Home's first moments; a Tab or a press out of the band still closes it.
- Pages show times by the core's time settings. The shell's document carries
  `data-time-zone` and `data-clock` on its root, the zone and clock `moxi.times.read()`
  gives each time it is served, and the gateway's document carries them beside its own
  attributes. A shell run in the foreground by `moxi ui serve` shows them by the
  settings too, whatever `TZ` that command's environment holds. `/m/ui/client.js` exports `times` (`clock`, `near`, `moment`, `day`,
  `date`, `timeOfDay`, `parseTimeOfDay`), which reads them at each call, `timesFor({zone,
  clock})` for a model's test, and `duration`, with the `Times`, `TimeAt`,
  `TimeSettings` and `TimeSpan` types in `client.d.ts`. The forms are the core's, held to
  the core's `time_cases.json` by ui's Node test; a zone the browser doesn't know, or none
  on the root, is shown in the browser's own zone.
- The reachability band, offline page, Phone settings, Health row and Settings save line
  use those page time forms. `moxi ui status`, the ui doctor rows, `moxi ui gateway
  devices` and the gateway's plain-text log use the core forms. Stored audit rows and
  `--json` output keep their UTC stamps.
- `GET /m/ui/api/times` gives `{"zone", "clock"}` as the shell resolves them now. When
  Settings saves a core `time.*` key it reads the route and sets the root's two
  attributes, so the tab's times follow at their next drawing.
- `document.body()` and `document.root()` take the root's extra attributes, each
  `data-<words>`, written after the theme's; a caller adds one by passing it, not by
  matching the root's text.
- The gateway's worker keeps the zone and clock from each document it passes on, and the
  offline page's root carries the last it kept.
- For module authors: `ui_times`, a fixture that runs a test in both arrangements a page's
  times are tested in (the root's clock opposite the browser locale's, its zone nine
  hours from the browser's), with `context()` and `check()`; and `Days` takes a `zone`,
  and with none cuts today in the zone the test's core `time.zone` sets, else in the
  machine's, as before. ui needs the core's `moxi.times`, with `words`, which 0.1.12
  carries.
- For module authors, a page's `Out` may declare a table whose keys are data with one
  value shape, `Out("table", items=<one Out>)`, in place of a map of key names to
  `Out`s: strict projection and the gateway cut every entry by that one shape, so a
  map whose keys a module's data chooses (a harness name, for one) keeps them. A table
  declared with a key map is unchanged.
- The package metadata names Linux, macOS and Windows as the systems CI covers.
- Every page's existing borders are now visible: `border` and `border-strong` hold
  3:1 against all four page backgrounds. The plain theme now distinguishes raised
  surfaces from the page, and the new quiet `track` token keeps meter and chart grounds
  at their former colour.
- Where Moxi writes the browser shell's PATH into its unit (macOS, and Linux unless your
  environment.d sets PATH), the check's fix for a missing program names `moxi install ui`,
  typed in your own terminal.
- The shell treats `/m/ui/box/<state>/<id>` as Home. `resume`, `name` and `project` are
  the states, and the id is one encoded segment. The band shows Home current and the
  page is Home's. A state the box has no name for, or an id missing, is not Home.
- The list keys are quiet while a `<moxi-ui-popover>` shows, wherever the page placed it:
  Escape then sends the popover's `moxi-popover-close` alone and leaves the pane open,
  and `j` and `k` no longer walk the list behind it. A `hidden` popover takes no key.
- A row component held open may report `bare: true`: Home then draws no line for it, and
  the component, shown at the row's full width, draws its own heading.
- The test shell (`moxi_ui.testing.shell`) passes the test kit's `MOXI_TEST_RUN_PID` on
  to the shell, its page servers and the `moxi` commands they run, so inside a test run
  the core's agent test answers there as it does in the test: a save that turns a timer
  on is judged the same inside an agent's session and in CI.
  ui now needs `moxi>=0.1.12`, the core that exports the name.
- The kept doctor run (`/m/ui/api/checks`, the topic `ui.checks`) and the doctor route
  (`/m/ui/api/doctor`) carry each row's `needs` from `moxi doctor --json`: the module, or
  `<module>[<extra>]`, an `off` row is about while it is not installed, else null. A
  value not in that form is kept as null, so it can't carry a path, and goes to the
  phone as sent; a `checks.json` kept from before reads with null.
- The doctor's `gateway`, `gateway login` and `gateway audit` rows, when `off` while the
  `gateway` extra is not installed (by the test `moxi modules` lists it with), now say so
  in a field of their own: `"needs": "ui[gateway]"`. With the extra they are a switch
  that is off and carry none. Their words are unchanged. ui needs moxi 0.1.10 or later.

- The gateway's `scrub` mark finds host paths in every system's forms, the same on
  Windows, macOS and Linux: a drive-letter path (`C:\x`, `c:/x`), a UNC or rooted
  backslash path (`\\server\share\x`, `\x`), and a path glued after a quote, a bracket or
  any other character but a letter, a digit, `_`, `.` or `-` (`"/srv/x"`, `(/srv/x)`). A
  folder name with spaces no longer lets part of its path through: a path now runs
  through the last later word of the text that holds a `/` or `\`, so a name such as
  `hooks C:\Users\you\My Projects\repo` reaches the phone as `hooks repo`. The cost
  falls on every field with the mark, prose included: the words between a path and that
  last word go too (`hooks /a/x and /b/y` sends `hooks y`).
- The kit gains the pieces a list page reads with, each from `/m/ui/client.js`:
  `<moxi-ui-frame>`, a list with a pane beside it that any control opens, at a width the
  page may set (`pane-width-px`), the pane taking the list's place under the shell's
  lines, with a back link, at 720 px and under; `popOut(module, route)` and the shell's
  window form at `/w/<module>/<route>`, the page alone under a line naming the
  item, with `Back into the page`, and `inWindow()`; `listKeys(on)`, the list keys `j`,
  `k`, Enter, `o`, `/` and Escape; `toast(text, action?)`, toasts with at most one action
  the page names, stacking to three; and `<moxi-ui-markdown>`, a Markdown reader that
  never runs raw HTML, with heading ids and a contents list.
- The confirm sheet takes marked lines of a change (`added`, `removed`, `same`) and its
  confirming button's own words, and `confirmRun(sheet, run)` shows it before an act the
  page runs itself. `confirm()` is unchanged.
- New colour tokens `kind-1` to `kind-5`: five muted colours in every colour set, light
  and dark, `plain` included, for the marks and labels of up to five kinds of item in one
  list. They are told apart from each other, from the state colours and from the text and
  accent colours, and each holds 4.5:1 on every background, so a kind's label can be
  written in its colour. The two `plain` sets' descriptions name them.
- For module authors, the signed-in page `moxi_ui.testing` gives (`ui_page`, and the
  first page of a `ui_contexts` context) opens on the shell's document at the new
  `LANDING_PATH`, `/m/ui/blank`, instead of on Home. That page places no module's
  component, and the kit's own sign-in refuses every request for another module, so a
  test shell starts a module's page server only when a test opens something of that
  module. A test that read Home from the page it was given now opens `/m/ui/` first.
- `<moxi-ui-mark>` takes two more flags, `moving` and `stalled`, for a page that knows
  whether the work on a step goes on. A moving mark draws a pulsing ring round its marker
  and a stalled one a still dashed ring with a pause sign, on the full, small and vertical
  rail alike; under the browser's reduced-motion setting the moving ring holds still and
  solid. The rings take `--moxi-rail-moving` and `--moxi-rail-stalled`, set from the
  theme's `--moxi-live` and `--moxi-warn`. The mark's name ends with `moving` or
  `stalled`, after its `label` or its state words, and a mark carrying both reads
  stalled.
- A rail marker's hover title is its accessible name.
- `/m/ui/client.js` defines `<moxi-ui-popover>`, a box of the page's content that hangs
  under, over or beside its `anchor`, kept in the window, and sends `moxi-popover-close`
  for Escape or a press outside it; and `<moxi-ui-switch>` with its `<moxi-ui-segment>`
  children, a segmented switch that is a radio group with one tab stop, its arrow keys
  stepping the choice, and sends `moxi-switch-change`. The README's "The popover and the
  switch" has their attributes and events.
- The Settings page draws a `choices` control as `<moxi-ui-switch>`: its chosen value is
  outlined in the accent, and the arrow keys step it.
- `/m/ui/client.js` defines `<moxi-ui-meter>`, a small bar with its used part, a tick and
  a label beside it, and `<moxi-ui-spark>`, a sparkline with a dot on its last value. The
  README's "The meter and the spark" has their attributes.
- `/m/ui/client.js` defines `<moxi-ui-tabs>` with its `<moxi-ui-tab>` children, a strip
  of fixed and closable tabs with an action slot after them and an end slot, the arrow
  keys with Home and End, and sideways scrolling when the tabs don't fit; it sends
  `moxi-tab-select` and `moxi-tab-close`. The README's "The strip of tabs" has its
  attributes and events.
- The Settings page draws a table a module keeps in a file of its own (the core's
  `CONFIG_TABLES`; the launcher's launch defaults) as one open block after the module's
  other settings and their `More` line: its title (`table_title`), its line
  (`table_line`), its rows under their sub-heads, each marked with the table's `applies`
  words, with a `refused` or `warning` line under a row that carries one. A
  `clear_only` row shows its value as a word with `Reset` alone. The foot adds `<title>
  are kept in <file>` (`table_file`). A table whose file can't be read shows its error and
  fix and no row; it is not counted. Find and the changed view reach the rows like any
  key, and `MOXI_UI_LOCKED_SETTINGS=<module>.<table>` locks the block.
- A failure reading one file never locks another's keys: when a module's config file
  can't be read, its own keys are read-only with the error, and its tables' rows, which
  `show --json` still gives in the error's `keys`, stay editable and save.
- An enum key whose value is not among its `values` keeps that value as the chosen one,
  so choosing it again is no change. A text key holding a bool shows `true` or `false`.
  An empty `path` value reads as unset, as an empty default does.
- A rail mark's count stays on one line: a count of two or more digits no longer breaks
  into a column of single digits beside its marker.

## 0.2.8 (2026-11-23)

- On the modules view, each block's card says `Reading…` until its block first takes up
  height, rather than showing an empty card while the block's script and first read
  are out.
- While reads that decide a page's layout are out, `client.js` marks the page root (the
  shell's `#moxi-panel`) with `data-reading="<n>"`, their count, and takes the mark away
  at none: each `api` read until its answer has been drawn, each `subscribe` until its
  first value (at most 5 s), each `place` until its element is placed. A user sees no
  change. For module authors, `moxi_ui.testing` gains the `ui_press` fixture
  (`moxi_ui.testing.browser.press`), a click that waits for the mark to go first, and
  `settled(page)`: press through it and a late answer can't move a control under the
  click. A page that never settles fails the press with the mark's count.
- `client.js` gains `readLater(read, ms)`, for a read a page decides on but sends after a
  wait (a list read again after a topic value, a field read once typing stops): the
  page root's `data-reading` mark counts it from the moment it is scheduled until its
  answer has been drawn, and the function it gives cancels it. A user sees no change.
- For module authors, `moxi_ui.testing`'s browser fixtures bound each of their own calls
  to Playwright that takes no timeout of its own (a context opened or closed, a trace
  started or stopped, the browser closed) at `CALL_S`, 60 s. Past it the fixture ends
  the Playwright driver and browser it started, and the call fails saying which call it
  was, so a browser that stops answering fails a test's teardown rather than holding the
  run with no end.
- For module authors, a call of `moxi_ui.testing`'s fixtures that returns after its bound
  ended the browser's processes (`browser.close`, `playwright.stop`) now leaves one
  `BoundWarning` naming the call and the bound, which the run's warnings summary shows
  even under `-W error`; it fails nothing.

## 0.2.7 (2026-11-22)

- Past its 20 sessions, the shell's sign-in store now evicts the least recently used
  session, not the oldest made, and never one that holds an open push stream or proxied
  request. Twenty sign-ins (CLI tickets, a phone) no longer sign out a desktop tab in use
  and end its live updates. When every session holds a stream, a sign-in still succeeds
  and the store keeps more than 20 until a stream closes. A session's last use is the
  last request it made, or the end of a stream it held. The gateway's phone sessions (4
  per device, 16 in all) are evicted least recently used first too.
- Settings compares a `path` key's value with its default as paths: a default under the
  home folder is joined with the platform's separator, and both sides are normalised
  (and case-folded on Windows) before the comparison. On Windows a path key left at its
  default no longer counts as changed in the list's counts and the changed view.

## 0.2.6 (2026-11-22)

- `client.js` gains `WaitClock`, the wait a page shows a line after (`Reading…` once its
  first read has been out 400 ms). It measures on the monotonic clock, and once its
  timer has fired it reads as due, so the render that timer asks for draws the line in
  every browser. A page that compared `Date.now()` with its start could miss it in
  Firefox, which coarsens that clock and can fire the timer a millisecond early by it.

## 0.2.5 (2026-11-22)

- A page may announce `band_unless`, a list of module names: while any of them is
  installed, the page has no entry in the band of pages, and its address still opens it.
  `/m/ui/api/modules` and `ComponentInfo` carry it on a page (`[]` when it names none) and
  null on any other component. A value that is not a list of module names reads as none.
- `<moxi-ui-rail>` sizes its small and vertical forms with custom element states, so it
  draws as designed from Chrome 125, Firefox 126 and Safari 17.4. Below that a mark no
  longer throws: an engine with no custom states, or one that takes only names starting
  with `--` (Chrome 123 and 124), draws each mark plainly, at a full cell's size, where
  before the whole rail failed to draw.

## 0.2.4 (2026-11-20)

- On the Modules view the Page servers block now sits last, under the Installed list, and
  its list is mostly drawn with the rest of the page. When the list arrives late it no
  longer pushes the blocks and links already on the page down by a few hundred pixels, so
  a click that lands on a link just as the list arrives opens what it pressed.
- A page's push stream closes as the page leaves. In Firefox, a reload or a navigation
  within about 50 ms of the view's topics changing could leave the shell holding a push
  stream no page read, beside the new page's own, for 30 s and more. Each such stream
  took one of the shell's 16 stream slots, and enough of them would make the shell answer
  `busy` and stop live updates. Nothing showed on screen.
- On Windows a process sample counts open handles as `handles`, and has no `fds`: in
  `/m/ui/api/servers`, a page server's `sample` and the shell's own carry `handles` there
  in place of `fds`, and `moxi ui doctor` shows `N open handles`. A handle count also
  holds events, threads and registry keys, so it is never compared with a budget's `fds`:
  the doctor no longer warns `232 open fds over its 64` for the shell on Windows. Other
  systems keep `fds` and its warning as before.
- On a wide page a Settings row's control stays on its label's first line in any sans
  face: the label and key take the width left beside the control and wrap there, the key
  on a line of its own when it doesn't fit. A row laid out for Adwaita Sans's widths no
  longer drops its control under the label in a wider face such as DejaVu Sans. At a
  phone's width a control still drops under a label too long to share its line.
- The test kit reads back what a page copied in any engine: `moxi_ui.testing.browser`'s
  `ready_copying(context)` readies a browser context and `copied(page)` returns the text.
  On Chromium it grants `clipboard-read` and `clipboard-write` and reads the clipboard.
  Firefox refuses a `clipboard-read` grant and WebKit a `clipboard-write` one, so there it
  returns the text the page last passed to `navigator.clipboard.writeText`.
- A check's name reaches the phone with each path that starts a word, or follows `:` or
  `=`, with `/` or `~` cut to its last folder name. The gateway sends a kept row's `name`
  (`/m/ui/api/checks` and the topic `ui.checks`) that way, so Home's Health row on the
  phone reads `repo · hooks proj-b` where a repository's row is named by its root, and
  `turns · start list: run:ctx` where a skipped entry names a program. A path runs to the
  next whitespace, and a path in another form is sent as it is. It comes with a new mark
  a page's `Out` may carry, `scrub`, beside `path` and `redact`.
- The test kit's waits for what must happen are long, so a busy machine does not fail
  them: `WAIT_MS` is 20000 (it was 5000), every kit context's default timeout, and
  `WAIT_S` is the same bound in seconds for a helper that takes seconds. While the plugin
  is loaded, Playwright's sync `expect` takes `WAIT_MS` too (its own default is 5 s), in
  any test that imports `playwright.sync_api`, the kit's fixtures or not. The test
  shell's request reads (`TestShell.session`, `call`, `wait_server`, `Session`) wait up
  to `READ_S`, 30 s, by default (they waited 10 s).
- The Settings page, at `/m/ui/settings`, replaces the settings view: a list of the
  modules with settings (the core, ui, then A to Z) with each one's count of changed
  settings, and one module's settings at a time. Each setting shows by its label, with a
  control by its type, its line, and `default <value> · Reset` when changed; settings the
  schema marks `common` come first and the rest behind `More`. Nothing is written until
  Save, which writes the shown module's changes, says what each answer was, asks before a
  change that can hurt, and keeps a value changed since the page read it. Find searches
  every module's settings, `N changed` shows every changed one, and leaving with changes
  not saved asks first. Addresses: `settings`, `settings/<module>`,
  `settings/<module>/more`, `settings/ui/pair` and `settings/changed`. `docs/settings.md`
  says how a module's page fields show.
- The modules view's Gateway section moved to Settings › ui, as its Phone group: Phone
  access and where phones reach it, Phone port, the paired phones with Revoke, Pair a phone
  and Activity. The group shows only while the gateway extra is installed.
- On the Settings page the top line's own `Settings` is hidden, and Tab skips it. On the
  phone, a Settings address says settings are changed at the desk, with a link to Home.
- ui's settings carry page fields: `Port`, `Light or dark` and `Look` show first, `Idle
  shutdown` in seconds, and `Phone access` (`gateway.enabled`) is changed at the terminal,
  `moxi ui gateway enable` and `disable`. ui needs moxi 0.1.9 or later.
- New route `POST /m/ui/api/settings/save`: one module's changes, as `keys`, `values` and
  `was` (JSON text) and `resets`, each change its own `moxi config set --json` or `unset
  --json` in the order sent. The shell reads the module's schema itself first and decides
  from that read alone what each key is; a key whose value is not its `was` is `moved` and
  not written. Each change answers `saved`, `unchanged`, `refused`, `moved`, `busy` or
  `failed`, with `finished` false for a command stopped before it ended.
- `GET /m/ui/api/settings` answers `listed`, the modules with settings, from the module
  listing alone, and a `module` not in it gets no section and runs no command. A section
  gains `file` (its config file, the home folder written `~`) and `count`; each key gains
  its page fields, `json` and `default_json` (its value and default as JSON text) and
  `changed`.
- `POST /m/ui/api/settings/set` and `/unset` read the module's schema first and refuse,
  with a 422, a key that is not its setting or that is changed at the terminal, so no page
  turns the gateway or the connector on or off. Their command may now run 20 s, past the
  settings file lock's 10 s wait, so a held lock answers as busy.
- A `table` setting given as a string is passed to `moxi config set` as its TOML text, so
  a table can be saved from its field.
- New route `GET /m/ui/api/gateway/state`: whether the gateway extra is installed, its
  switch, whether it serves, its address and who can reach it, whether phones read only,
  and why it doesn't serve. `POST /m/ui/api/gateway/pair` also answers `until`, when the
  code ends.
- `client.js` gains `holdLeave(ask)`, which holds the shell's moves off a page while it
  has changes not saved and asks it first, and `setAddress(module, route)`, which writes
  the page's own address in place. `navigate()` asks a page that holds. The README's "A
  page that holds changes" has both.
- A page handler may raise `BadRequest(key, reason)` from `moxi_ui.loopback.api` for a 400
  about a body its `Field`s can't refuse alone.
- New in `moxi_ui.settings`: `read_schema`, `find_key`, `save_one`, `is_changed`,
  `is_drawn`, `file_of`, `SchemaRead`, `SAVE_SHAPE` and `WRITE_TIMEOUT_S`.
- The contract check (`ui_component_check`) waits up to `WAIT_MS` (20 s) for each of
  `tokens` to reach a colour of the placed component, or up to `token_ms`, so a part
  drawn from data that arrives after the first render (a pushed topic's first value)
  counts. Before, it probed once two frames after the first render, and a slow push
  failed the check.
- The shell reads the modules list once more when its first read at load gets no
  answer. On a phone in Firefox, the gateway's worker being replaced dropped that read,
  and the page said `No module named ui` until the push stream sent the list.
- `ui_contexts(color_scheme=...)` also sets the scheme on its signed-in page with
  `page.emulate_media`, so the page shows it in Firefox too. Firefox kept a context's
  scheme from every shell document, each sent with `Cross-Origin-Opener-Policy:
  same-origin`, and a test in dark mode saw light colours.
- `moxi_ui.testing` makes the `--ui-traces` directory when the run starts, a relative one
  taken from where pytest started, so a failed browser test keeps its trace there even
  when the directory is outside every test's tmp (a directory in the repository). The
  teardown that keeps a trace no longer makes that directory, which the test kit's fence
  refused: every failing browser test also errored and kept no trace.
- `moxi_ui.testing.phone` gains the two helpers a module's phone test needs:
  `gateway_shell(home, site=(), *, port=None, enabled=True, address=True, start=True,
  **options)`, a gateway-mode test shell with its port set, its tunnel address written and
  its hold waited for, and `pair_page(context, shell, *, passkey=False)`, which pairs a
  browser context through a `PhoneBridge` and gives its page on the signed-in shell
  document. `free_port`, `hold_port` and `wait_hold` come with them.
- Keyboard order follows what is seen. Home puts its rows in the document in the order
  shown, so Tab reaches a risen row before the rows under it; a row that moves takes its
  component along, which gets one `disconnectedCallback` and one `connectedCallback` and
  is not placed again, and an element inside a row that held the focus keeps it. A row
  component must hold up under that move and not report `null` on the way
  (`docs/home.md`, "Order").
- With the band of pages open, Tab goes from the page-name button to the band's first
  name and from its last name to `Settings`; from `Settings`, or from the last name where
  `Settings` is hidden, the band closes and Tab goes on into the page. Shift+Tab walks
  back the same way. With the band closed Tab is the browser's own.
- Health's `Check again` hands the focus to `Checking…` while the run lasts and takes it
  back when the run ends.
- Home moves its column aside for a main piece's side panel. The piece dispatches a
  bubbling, composed `moxi-home-side` event with `detail: {width}`, the width in px of a
  panel it draws fixed to the window's right edge, and from 1100 px of window Home puts
  its column's centre at the centre of the window less that width. A width of `0`, or
  the piece leaving the spot, puts the column back; under 1100 px the column stays and
  the panel lies over the page. `docs/home.md` has the contract.
- New environment variable `MOXI_UI_LOCKED_SETTINGS`: a list of full setting keys
  (`<module>.<key>`, separated by commas or spaces) that the shell's pages may not change
  for that run. An entry locks its key and every key under it, and a write to a key
  above it (the table that holds a locked entry) is refused as well. The settings routes answer
  a write to one with a 422, the settings read marks each key and switch-table entry with
  `locked`, and the form shows a locked field off with one line. Unset or empty, nothing
  is locked.
- Changed for callers: `moxi_ui.settings.change`, `read_section` and `descriptor` take
  `locked`, the locked entries; a field descriptor and a switch-table entry carry `locked`.
- The default theme is now plain: near-white paper or near-black, one text colour, greys
  and one blue accent, with states told in words. The colours until now, calm-workbench
  in light mode and midnight-neon in dark, are the theme `midnight-neon`, unchanged;
  `moxi config set ui theme.palette midnight-neon` brings them back.
- New setting `theme.palette` (`plain` or `midnight-neon`, default `plain`). The shell
  document's root carries it as `data-theme-name`, beside `data-theme`, at the desk and on
  the phone. `theme.mode` still picks light, dark or the browser's scheme within the theme.
- New colour tokens: `on-accent`, text on the accent's fill, and `danger`, a launch
  setting that can do harm.
- `--moxi-font-sans` and `--moxi-font-mono` lead with Adwaita Sans and Adwaita Mono, the
  earlier stacks after them; no font file ships. `--moxi-font-size` is 15px and
  `--moxi-font-size-sm` 13px.
- `tokens.json` names its themes in `$themes`, each a light set and a dark set of
  `$sets`, the first the default. The build refuses a theme without one of each, a set in
  two themes and a set in none. `theme.css` holds the default theme on `:root` and a
  block of colours per other theme under `:root[data-theme-name="<name>"]`.
- `setTheme(mode, name?)` in `client.js` takes the theme's name as a second, optional
  argument.
- The pair, sign-in and offline pages and the installed app's colour take the default
  theme's colours, whatever `theme.palette` says.
- Changed for callers: `moxi_ui.document.body` takes the theme's name after the mode.
- The shell's bar and menu are now one top line: Moxi, the current page's name with a
  caret, and Settings alone at the right. Pressing the name opens the band, a layer over
  the page that lists every page by name; a pick, Escape or a click outside closes it.
  Names that do not fit one row wrap onto further rows, and at 720 px and under the band
  is one name per line.
- A module's `page` component may name its place in the band: `group` (`daily` or
  `setup`) and `order` (0 to 999, lower first; then by title). A page that names neither
  is in `setup` at 500. The shell's own Home is first and its Modules last.
- The modules view moved to `/m/ui/modules`. It and the settings view carry no title of
  their own; the top line names the page. The document's title is `Moxi` while the panel
  holds a message and no page.
- `ComponentInfo` in `client.js` carries `home_as`, `group` and `order`.
- `/m/ui/` is now Home: one main spot and a row per module with something to report. A
  component takes a seat with `home_as` (`"main"` or `"row"`) and `order`; a row component
  reports its line with a `moxi-home-row` event and Home draws it, puts the rows that need
  you first and opens a row's component in place. `docs/home.md` has the contract and the
  `needs` and `order` scales. With no main piece installed the spot says `Nothing needs
  you.`
- On the phone every page says `This phone reads only here.`, first under the top line.
- A block with `home: True` and no `home_as` is on the modules view, at `/m/ui/modules`,
  and no longer at `/m/ui/`.
- New component `health`, the shell's own row on Home: whether the doctor's checks pass,
  from the run the shell keeps. Opened, it lists the checks that fail or warn with their
  fixes, and `Check again` runs the doctor.
- The kept doctor run: `GET /m/ui/api/checks` answers with it and starts a new run when
  it is old, `POST /m/ui/api/checks/run` starts one now, and the topic `ui.checks`
  carries it. The shell keeps it in `checks.json` in its state directory, a declared
  store that `moxi uninstall ui --purge` removes.
- New element `<moxi-ui-row>`, defined by `client.js` beside the form: the two-line row
  of a list. Line one is `name`, `where` and a `fact` at the right end; line two is
  `lead`, `lead-more`, `time` with `rest`, and `tail`, a middle dot between each two, then
  the slot `acts`; line three is `note`. An unset attribute draws nothing, and a row with
  a name alone is one line. `open` shows the default slot's content under the lines. A
  row with `toggles` shows a pointer and sends `moxi-row-toggle` for a click on its lines
  outside `acts`; the page sets `open`. Its line one is the tab stop, a button whose
  `aria-expanded` follows `open`, and Enter or Space there sends the event too; Space
  does not scroll the page. A click that ends a selection of text does not toggle, so a
  name can be copied. When line one is too narrow the where and the name are cut before
  the fact. `docs/row.md` has the list. `client.d.ts` gains `RowElement`.
- `<moxi-ui-row>` gains the slot `acts-one`, at line one's right end after the fact, so a
  row with nothing on line two stays one line with its act beside it. The slot sits
  beside line one's button, not inside it, and is never cut; a click or key in it sends
  no `moxi-row-toggle`, as for `acts`. A page that leaves it empty draws as before. A page
  that fills it needs a ui with this slot.
- New element `<moxi-ui-rail>`, defined by `client.js`: a line of step markers, each
  `<moxi-ui-mark>` child one cell. A mark's `state` is one of eight shapes (`done`,
  `none`, `yours`, `failed`, `owed`, `waiting`, `todo`, `child`), with a `word` under it,
  a `count`, a `label` for its accessible name and an opaque `key`; the flags `settled`,
  `here`, `open`, `quiet` and `wide`. The line is solid from the first marker through
  each settled one up to and including the first not settled, and dashed after. A click,
  Enter or Space on a marker sends `moxi-rail-mark` from the rail with `{key}`; the page
  sets `open`. `size="small"` draws a picture with no buttons, and `vertical` stacks the
  marks with their labels and words. Cells take `--moxi-rail-cell` (56 px) and
  `--moxi-rail-label` (132 px). `docs/rail.md` has the list. `client.d.ts` gains
  `RailElement`, `MarkElement` and `RailMark`.
- New colour tokens `state-done`, `state-yours`, `state-yours-soft` and `state-failed`:
  a green, an amber, an amber tint and a red in every colour set, `plain` included, for
  a step's state on the rail. In calm-workbench and midnight-neon they are those sets'
  `ok`, `attention`, `attention-soft` and `error`; in `plain`, where those are the text
  colour and a grey, they are colours of their own. The two `plain` sets' descriptions
  say so. Each is held to the text floor, 4.5:1, on every background.

## 0.2.3 (2026-11-08)

- The shell's console script `moxi-ui-serve` is now `moxi-ui-shell`. Run `moxi install
  ui` so the install plans the shell's unit again under the new script.
- `moxi ui gateway on` and `off` are now `moxi ui gateway enable` and `disable`, with no
  alias.
- Public names renamed for the naming rules (callers passing the old keyword or reading
  the old name must change): `moxi_ui.api.check`: `page` is now `for_page`.

The first public release.

- The README gains a section for using the shell: install, the verbs, how the shell
  runs, its port and settings, and which modules show pages. Its gateway section says
  the gateway's port can be taken while Moxi isn't running, that macOS and Windows have
  no provider check, and what to do on a machine others log in to. The README's links
  work on PyPI.
- The package metadata gains keywords and classifiers.
- The theme is two named colour sets: calm-workbench, a warm paper grey, in light mode
  and midnight-neon, a near-black violet, in dark mode. `theme.mode` switches between
  them as before, and its default, `system`, follows the browser. The old blue-grey
  colours are gone.
- New colour tokens: `live-soft`, `launching`, `launching-soft`, `selected`,
  `selected-soft`, `attention`, `attention-soft` and `series-1` to `series-6`.
- `tokens.json` names its sets in `$sets`, and each colour token holds one value per
  set; the build refuses a file that doesn't, and set values on any token but a colour.
  A test holds each set to contrast floors (4.5:1 for text, 3:1 for control edges and
  chart series).
- The pair, sign-in and offline pages take their colours from `tokens.json` when built,
  and follow the browser's light or dark scheme.
- The installed app's colour is calm-workbench's background.
- The shell menu marks the current page with the selected colours.
- A page's sources hold no colour of their own: the web build refuses a hex colour, a
  colour function or a named colour in a module's page sources, unless a comment on its
  line holding `colour-fixed` says why. The QR code and the confirm dialog's scrim keep
  theirs.

## 0.2.2 (2026-11-08)

- The width check no longer counts an element held by a scroll container (`overflow-x` of
  `auto` or `scroll`) that itself ends inside the viewport, as its docstring always said:
  a table that scrolls sideways in its own wrapper passes. An element cut off by
  `overflow: hidden` or `clip` (inside such a container too), held only by a container
  that passes the edge itself, or placed `fixed` or `absolute` outside the container's
  reach is still named. Every module
  that runs the check gets the looser rule.

## 0.2.1 (2026-11-07)

- `moxi ui open` and the gateway's runtime-dir check accept a home given by `MOXI_HOME`,
  since the unit that home wrote runs with it. Module locators (`MOXI_UI_HOME` and the
  rest) are still refused. The fix line names the socket units the core gives this home.
- `moxi_ui.cli.FIRST_SOCKET_UNIT` is replaced by `first_socket_unit()`, since the name
  depends on the home.
- ui needs moxi 0.1.6 or later.

## 0.2.0 (2026-11-07)

- The page-server base moves into ui as `moxi_ui.loopback`, reached through ui's API
  module. ui no longer needs moxi-loopback; it requires starlette, uvicorn and h11
  itself.
- ui offers interface 3: interface 2 plus `api.loopback`, the page-server base, which
  every page module now loads with `moxi.modules.load("ui", interface=3)`.

## 0.1.1 (2026-11-07)

- The terminal check moves from the core into ui as its interface 2, `moxi_ui.terminal`
  through the new API module `moxi_ui.api`.
- ui needs moxi 0.1.4 or later, the core that writes the terminal record.
