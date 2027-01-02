# Changelog

## Unreleased

## 0.2.4 (2027-01-01)

- 0.2.3 was never published on PyPI. An upgrade from 0.2.2 brings the changes listed
  under it below as well.
- An early reset of a plan window is recorded and told once per reset time it passed over
  (within 60 s), where duplicate readings from two sources or a late stale reading could
  record and send it up to four times.
- Stored cloud rows take their lane's new rank when live lanes shift the ranks, in the
  same transaction as claiming their keys, matching how archive rows move.
- On the Sessions tab, `To resume` reads `no cost` while the cache is warm (dropping
  `warm,`, which the adjacent Cache cell already shows), so rows fit on one line from
  1280 px up. Compare and a session's own tab keep `warm, no cost`.
- The Overview's calendar heads its weeks with their months' names, `Dec` and `Jan`,
  on both sides of a new year: a week of another year no longer stands under its whole
  date, and the heads no longer print over each other.
- On the Projects tab (Folders without the projects module) the range menu stands on a
  line of its own above the charts and the table, which it sets both, at every width and
  first in the page's order, and the two days of a range of one's own stand directly under
  it; the table's heading no longer holds it.
- The doctor now explains every Usage problem in a plain sentence, with the remedy in
  words and a command you can copy when it can be run on its own; an agent that may not
  run `moxi usage index` or `moxi usage prices update` is told you run it at your own
  terminal, and is given no command to copy. The Modules page shows Usage's short line,
  and the limit-notice timer has a name and says what it is for.
- Price `claude-opus-5-5-high`, Antigravity's Claude Opus 5.5 at its high thinking
  level, at Claude Opus 5.5's prices, in the shipped table and in every price update.
- An opening of a group can carry its repo, a guess and a result, each saved once
  (`save_guess`, `guess_group`, `save_result`, store step 12); a guess is refused once
  its opening has closed. `usual_ranges` gives a repo's usual range of the whole and of
  one part, named by one or more labels, from its newest 40 complete finished openings
  once it has 20, `held` says whether a result fell inside, above or below its guess, or
  not known, and `moxi usage points record REPO` lists a repo's builds with the share
  that held over the last 40 judged and how many were left out. A window whose rate is
  not steady shows no figure, in `points group` too. Interface 24.
- Group usage reads openings and runs together and marks figures as lower bounds
  when runs expire. The CLI rounds lower bounds down. A repeated close leaves a
  reopened group open.
- A queue run's usage record can carry a label, the group of work it was made for and
  its part in it: `begin_job` takes `group` and `part`, and `label_run` gives one later
  by the run's id. A group is opened and closed with `open_group` and `close_group`,
  more than once if need be, and a run counts to the opening that was open when it
  started. `moxi usage points group GROUP` and `group_usage_points` give what an opening
  used, as a whole and by part, with the runs counted and not counted and whether it is
  complete. An ended run of an opening that is still open is kept past
  `points.history_days` until the opening closes. Interface 23.
- `moxi usage limits` tells a large fall of a Claude window before its reset that was no
  reset: `7d fell to 19% used at today 7:01 PM, 68% used before, ahead of its reset at Thu Dec
  31 7:21 PM`, under the account's line, and as `fall` on the row in `--json`. A fall is 20
  percent points or more between two consecutive readings of one period; a fall to 1% or
  less stays an early reset.
- `moxi usage limits` no longer ages an account's line by a window Claude has stopped
  reporting: the age at the end of the line is the oldest among the windows still
  reported.
- The usage-point floor counts a current Claude answer of no window as 100 points left
  before the job's predicted share. The connector and Usage page explain the absence,
  and `moxi doctor usage` counts direct answers when it lists the windows read.

- With a core that lists what an install chose, `moxi install usage` no longer asks about
  the worker ceiling, the limit notices' timer or usage's optional extras. The ceiling and
  the notices stay off until you turn them on, and the list at the end of the install
  gives the command for each.
- Usage explains when Claude Code got no new limits from Anthropic and keeps any
  previous reading at its original time.
- With or without turns installed, usage can read the 5-hour and 7-day limits of an idle
  Claude account without a prompt or model request. Direct answers carry Claude Code's
  fetch time and stay separate from session history. For this usage starts Claude Code
  itself, with that account's sign-in; each start rewrites the account's `.claude.json`
  and may renew its sign-in. To stop these reads, turn off "Read idle Claude accounts" in
  Settings or set `limits.pull_claude = false`.
- `moxi doctor usage` names the live recipients of notices set to steer when comms
  says those notices will wait for the turn to end.

- Grok's weekly limit reader trusts its own empty folder for each dashboard launch and
  mentions Grok's own questions, such as the folder trust prompt, when the dashboard
  does not get ready.

- A words-file write in the message-file folder counts toward hand-in once the session
  record shows it succeeded, even if its file is still on disk.

- A stopped session may also write a words file for `moxi comms send --message-file` where
  comms has it go: a new `.json` file directly in the folder comms names for the session's
  message files, with `Write`, or added with `apply_patch` on Codex. Nothing else may be
  written, edited or read there. usage asks comms for the folder only when such a write is
  judged outside the hand-in folders; without comms, with one that names no folder, or
  where that is the working folder, the stop allows what it did. A refused file write says
  where a words file may go, and `hand_in` counts such a write, and a words file a Codex
  patch added, also while the file is still there.
- A stopped Codex session's patch can add a words file only at a new destination.

- A stopped session may run comms' message verbs as the exact comms command comms
  stamped for it (`MOXI_COMMS_COMMAND`, from the guard's own environment, compared as
  text in the shell's own form, POSIX or PowerShell), besides the bare `moxi comms`; a
  `moxi` by any other path, a second command and any other verb are refused. It may
  write a `.json` words file for `moxi comms send --message-file` with `Write` under its
  handoff or round folder, and on Codex add one with `apply_patch`; no other file type,
  no `Edit` of one, nothing in the project folders. The refusal of another file type
  there names the words file. `hand_in` counts these steps by the same list.

- usage's doctor rows come in a few seconds on an index of millions of requests that is
  not in memory. The `index` row counts the requests from two small indexes, and says so
  when there is no time left for them; the rest of the row is the same.
  `models.unpriced` looks at the newest 100,000 requests when the last 30 days hold more,
  and says since when; `points` counts attributed requests up to 100,000, then says `over`.
- The doctor's `points` row counts the requests with an account from the stored claims, in
  under a second on an index of millions of requests, where it took longer than the doctor
  waits and usage showed no rows. Its number and words are the same.
- Prices, a session's tab and Compare are drawn with the kit too: each part a heading over
  a box and each table in the kit's look. Prices' models with no price are one notice, its
  `Add a price` buttons under it, and a refused price is a failure notice. A session's tab
  names the session in a second heading under the page's title; its ended line past the 2×
  mark and a cold cache's line lead with the problem mark in heavy words rather than the
  warning colour, and its subagents' rows carry their models beside their names. `Went to`
  shades each class as the daily chart does. The page's old table and button styles and
  its warning colours are gone, and focus takes the accent.
- Sessions and Projects are drawn with the kit, as Overview and Windows are: Sessions' filters
  in two toolbar rows and its rows in a box in the kit's table look, one line a row from
  1280 px, a `codex` chip, `Compare` and `Load more` as small buttons and `No session here.`
  as an empty state; Projects' charts and places as two sections, each its heading over a
  box, a long name wrapping whole rather than cut, and `Nothing was used in this range.` as
  an empty state. Neither tab, nor the strip's meter while its window fills early, takes the
  warning colour any more: `past 2×` is told in heavy words, and the mark on `Prices` takes
  the text colour.
- `session-facts` adds, after a session's `context` figure, `context 1.5x` and `context 2x`
  with the tokens at those marks, each only when the mark has a number above 0. The marks
  are not multiples of each other.
- `moxi doctor usage` no longer shows a failed row in place of its last rows, and a text
  that names a usage command no longer fails, where turns is installed but the part of it
  that answers which commands a session is refused can't be loaded: nothing is refused
  then, as where turns lacks it.
- usage counts GitHub Copilot CLI's sessions. `copilot` joins usage's harness list, last,
  so the index gains a `copilot` lane after `pi` and every archive lane ranks one on
  (from 8); the reports, `context`, the marks and the page take `copilot`. A session's one
  file is read once for all its agents, so a helper's tokens are in the session's sums
  once, however the file is read, and the `session`, `terms` and `requests` reports show
  them as the helper's (kind `subagent`, in `subagent_cost`). The session's context fill,
  cold resume, restart point, turns and compactions are its main agent's alone; a helper's
  compaction shows on no agent. A Copilot usage line with no `usageId` is a place in one
  file, a helper's (`<agent>:line:<n>`) too. Every other harness's rows and keys read as
  before. The allowlist reads a Copilot call by its own fields (`Bash` by `command`, the
  file tools by `path`), but the worker ceiling still names no Copilot call.
- The commit switch, the stop's and a ceiling scope's, keeps its `HEAD` reads and baselines
  on disk: in `STATE/usage/stop/<harness>-<session_id>.heads`, and in `heads` beside an
  agent's markers. The sweeps that delete latches and markers delete them. A run without
  the switch gets no file. `heads` also keeps the latch of an agent that made a commit past
  its `warn_at`: it holds in every folder, in each process and while the record can't be
  read, with no git started, until the row's `warn_at` changes. The wait for either file's
  lock takes a part of the check's time at most; then the switch goes on in memory. Each
  file names the warn mark it was written at, and a run with another mark takes no baseline
  from it.
- The stop and a ceiling scope decide the hard mark from the record before `HEAD` is read,
  and start no git once it is passed. A git asked for `HEAD` answers within the check's own
  time or is ended: 0.4 s after the stop's check began, 1.6 s after a ceiling scope's. A
  `HEAD` that isn't known leaves the reads and baselines as they are, and the next call reads
  it again.
- The stop's judge and the ceiling's name what they import (`LOADS_FIRST` in usage's guards
  file), so a check that is a process of its own loads it before the judge's time starts.
- The stop and a ceiling scope read the model table once for each call they judge, not once
  for each request the call's record gained.

## 0.2.3 (2026-12-24)

- The token index reads sessions' store of pulled cloud Claude Code sessions as a `cloud`
  lane, ranked after the live lanes and before the archives. A request a copy shares with
  another lane's file is counted by that file, so a session teleported by hand counts once
  and no account's figures move; a schema step claims every request again. An empty
  listing of the store lets its rows go, and a copy whose folder changed has its project
  looked up again. Reports, their `--json` (`lower_bound`) and a copy's session tab say once
  that figures counting a copy are a lower bound, with what sessions says a copy lacks.
- usage's new `session-facts` component tells Home how full each recent session's context
  is: by session claim, one `context` figure, tokens over the window with the 1x mark as
  its tick, and no fact where the context or window is not known. It needs the moxi-ui
  released with it, which reads facts' figures.
- Overview tells the models with no price as one notice under `Needs a look`, with `Price
  it` under it (a line a model when there are several); Overview's and Windows' tables take
  the kit's table look; and where the 13-window grid's first column's month name would
  touch the next, the first gives way.
- The page tells reads that failed for one cause once: one failure notice per cause, with the
  reads' names folded behind `Show the N reads`, over the dim lines, in place of a line for each read.
- The page opens with a header over its tabs: the title `Usage` and one line saying which
  window leads, this window's cost so far and when the sessions were last read. The page
  takes the kit's page width, and the band over the tabs is drawn in the page's own colours.
- Overview shows one tile per plan window, each with its figure, meter and times and no
  state colour; the curve and pace sit in one box under them, and each of Overview's and
  Windows' groups is a section with its heading over a box. Windows keeps no width cap of
  its own.
- The 13-window grid leaves out a month's name that would print into the one before it,
  the pace chart's end labels sit over its lines in a halo, and Token kinds' line wraps
  rather than cut its words.
- The worker ceiling covers Grok Build's and Muse Code's subagents. A Grok subagent is
  read from its own session, found by its own id over turns' ACP host and through turns'
  hook in Grok's own folder alike, and its context is the size Grok writes on each tool
  call, which holds that call's output too; a Grok subagent whose record isn't found, or
  whose tool calls carry no size, is a failed check, and the sum Grok writes when a turn
  ends is never read as a context. `ceiling.scopes` don't apply on Grok: a Grok subagent
  is judged by `ceiling.warn_tokens` and `ceiling.hard_tokens`, and with either at 0 one a
  scope matches is a failed check. On Grok the ceiling reaches the hook in Grok's own
  folder once `moxi install turns` runs with it on. A Muse subagent is the child its
  session binds. Past the hard mark the allowlist reads Muse's `bash` as the shell tool
  and `write_file` and `edit_file` as the hand-off writes, by their `path`, and Grok's
  `run_terminal_command` and `Shell` as the shell tool and `write` and `search_replace` as
  the hand-off writes, by their `file_path`; neither has a hand-off read, Muse's
  `powershell` is refused (on Windows a latched Muse subagent can't commit), and a tool
  of either spelled as one of the allowlist's is refused as `Muse's <name>` or
  `Grok's <name>`. turns' launch line and `moxi doctor turns` no longer say the ceiling
  covers no Grok or Muse call; they still say so for Copilot and Pi.
- `moxi usage context` on a Grok Build session shows the size of its newest tool call,
  where it showed the sum over the last turn, and says "the session has made no tool call
  yet" before it has one. On any harness, a newest request that gives no input count is
  reported as a record that can't be read, with sessions' reason.
- The index's worker processes start the same way from every folder.
- With this release's sessions, usage counts the tokens of Muse Code's helpers, which it
  left out, so Muse totals can rise at the next pass. A Grok Build helper is filed as a
  subagent under its parent session, where it was a session of its own; Grok's totals
  don't change.
- The stop's commit switch reads `HEAD` through the core's git call (`moxi.git`), within
  the same 2 seconds. The folder a tool call runs in now decides which repository is read,
  where a `GIT_DIR` in the session's environment did before.
- `moxi usage` reads the launch's `usage_cli` level (`MOXI_USAGE_CLI`) before it runs a
  command: `off` refuses every one, `own` admits only `context`, `restart-point`, `marks`,
  `requests` and `terms --session` naming the agent's own session (as the launcher's
  launch log holds it), and `all` every one; a refusal prints one line and exits 3. A run
  without the stamp, the user's own terminal included, is not limited. Interface 16 adds
  `CLI_ENV`, `CLI_OFF`, `CLI_OWN` and `CLI_ALL`. Texts that tell their reader to run
  `moxi usage index` or `moxi usage prices update` name the user at their own terminal
  where the reader would be refused it. Once this is installed, an agent the launcher
  starts is refused `moxi usage` unless its launch sets `usage_cli`.
- The worker ceiling covers Antigravity's subagents. Past the hard mark its allowlist
  reads Antigravity's `run_command` as `Bash` and `write_file` and `edit_file` as `Write`
  and `Edit`, by the fields turns adds or else Antigravity's own (`CommandLine`, `Path`),
  refusing a call whose two differ; `read_file` and Antigravity tools spelled as another
  harness's are refused.
- `prices.fetch_unknown` (off by default): the launcher's watch has usage fetch the price
  table, as `moxi usage prices update` does, for a model a session was told has
  estimated marks, at most once a day per model. Interface 22 adds
  `fetch_unknown_prices` and its `PriceFetch`: it keeps each try in
  `STATE/usage/price-fetches.json` under a lock before it fetches, and ends after 60 s
  in all. With the setting on and the launcher installed, the words of an estimated mark
  add that Moxi fetches the price table once a day.
- A limit rule may set `min_usage_points_left` and `when_usage_points_unknown`:
  `room(..., work=LABEL)` refuses a job whose predicted share would leave a window under
  the floor (`usage-points`), waits where it can't be told (`usage-points-unknown`) and
  says what clears it, uses a window's last known rate in the plan epoch when the last
  two days give none, and leaves the floor off a window with no rate ever known.
  `moxi usage room` takes `--min-usage-points-left`, `--when-usage-points-unknown` and
  `--work`. A share above zero that rounds to 0.0 prints as `under 0.1`.
- Interface 21 is interface 20 plus the safety limit on context: the setting
  `marks.safety_limit_percent` (0, no limit, as shipped; 1 to 80, refused outside),
  `safety_limit_percent`, the stamp's name `SAFETY_AT_ENV` (`MOXI_USAGE_SAFETY_AT`),
  `session_safety` and `SessionSafety`. A stamped main session is told once per rise past
  that percent of its window, in one line that says how it hands off; its launch's notice
  and the safety speak once between them when less than 10 points apart. The marks file of
  a stamped session holds `safety_armed_at` from its first tool call, and the doctor's
  `marks` row counts stamped sessions whose size can't be read or whose window is assumed.
- `finish_job` runs no index pass for a run with no session id: it has nothing to join,
  and the pass could wait up to `index.wait_s` for another one to end. Its result is
  the same, and the next pass indexes what the run wrote.
- Interface 17 is interface 15 plus `observed_account`: the account a launch's own
  sessions root belongs to, with no home variable, or None when the root is no one
  account's or the launch stamps another account. The launcher uses it to log a queued
  run that selects no account under that account, so every queued run of a harness
  usage reads has a job row.
- `MOXI_USAGE_WARN_AT` and `MOXI_USAGE_CROSSING_AT` take a percent of the context window,
  `<n>%` with n from 1 to 90, besides `1x`, `1.5x` and `2x`: it fires when `moxi usage
  context` reads that percent, for the main session only (an agent's notice is then at
  `2x`), and says it is an estimate when the window is borrowed or assumed. Interface 20
  adds `is_mark`.
- A session whose context marks are estimated is told so at its first tool call, in one
  line per model: what the marks go by, how the real numbers get in and the window they
  are capped to. `moxi doctor usage`'s `models.unpriced` also names a model with no
  cache-read price of its own and says what each model's marks would go by, and
  interface 18 adds `session_estimates`, the models a session was told of.
- Usage records an unscheduled reset, a window whose share fell from 5% or more to 1% or
  less before its reset time, in a new `unscheduled_resets` table of the readings store,
  shows it in `moxi usage limits`, its `--json` and the page, and tells it through a new
  `[[notice]]` kind, `unscheduled-reset`, to the recipients its row names; with no such
  row nobody is told.
- The worker ceiling and the stop raise when they can't check a call, where they let it
  run with nothing said: turns still runs it, and the session reads nothing of it, since
  the guards file names both in `LOG_ONLY_BREAKS`; the reason is in turns' log and
  `moxi doctor turns`. A turns that doesn't read the name tells the model in one line.
  Each raises when a session's or an agent's record isn't
  found or doesn't read, when a mark can't be worked out, and when a marker or latch that
  is there can't be read, and the ceiling also when usage's config doesn't read (the stop
  keeps its shipped words); the log says so once per kind and process. A refusal already
  earned stands, a marker or latch that can't be written no longer lets the next call
  through, and a new subagent whose record isn't written yet still passes. The ceiling
  waits up to 2 seconds for a check. Each guards file names the settings its guards read,
  `SETTING_KEYS`.
- `moxi usage points` counts in points: a point is 1% of one usage account's window. A
  job's, a burn's and a profile's figure is its cost at the model table's prices, turned
  into points by the window's rate, the percent the provider moved per cost. The rate
  collects until 5 complete intervals and 3 percentage points of movement, reads
  typical, conservative (highest) and optimistic (lowest), and says `changed` when the
  latest intervals fall outside its bounds; an interval with no use on this machine counts
  as above any rate. A model with no price makes the figure unknown and is named with its
  fix, and a job whose requests reported no token count has an unknown cost, not 0; the
  cost itself is never shown. Text gives one decimal and a table per window length, 5h,
  then 7d, then any other; JSON keeps full precision. `points jobs` profiles 30 days by
  label and harness, leaves out runs that failed to launch or ended in a synthetic error
  unless a model's tokens were recorded, and counts runs with no end beside the profile.
  An account whose harness has no usage reader (OpenCode, Pi) and an Antigravity group
  read with no rate and say why. `points.burn_hours` (24) sets the recent burn's window.
  Python interface 19 exports the shapes, and interfaces 14 and 15 load with them.
  Doctor's `points` row counts accounts with no usage reader and the evidence the rates
  collect from.
- A plan window's `allowance` is refused when usage loads its accounts, naming the row,
  the window and the fix: remove `allowance` and `unit`. No harness documents a counter
  they could be measured by.
- The model table knows Gemini 4 Neon's Standard prices, under every thinking level
  Antigravity records it with (`gemini-4-neon-low` to `-xhigh`): $3 input, $0.15 cached
  input and $15 output per million tokens. Before, a cost report counted Antigravity's
  Neon tokens as unpriced.
- `moxi usage limits` says what a window's fill time rests on: `full by 7:40 PM on a
  straight line over the last 60 minutes`, the minutes being `limits.projection_minutes`.
- With no accounts list, usage reads the sign-in of the folder the harness's own variable
  names (`CLAUDE_CONFIG_DIR` for Claude), the one its transcripts and limits readings come
  from.
- Usage notes who each account's folder is signed in to, as a digest of the name the
  sign-in read gives, and when a folder is signed in to another account it files the
  readings and session files of that time under no account, takes no tier from that
  sign-in, and says so, with what to type, in `moxi usage accounts`, `moxi usage limits`
  and `moxi doctor usage`. `SigninResult` gains `changed_since` and `same_as`. The readings
  store takes a step: an older usage refuses the store once this one has opened it.
- While a session's crossing stands, each end of one of the main session's subagents asks
  the crossing handlers again, with a `Crossing` whose new keyword-only `is_reminder` is
  true and whose other fields are the crossing's own, unless a line already went out and
  nothing since shows a new request of the main session. usage gives no line of its own,
  and a handler that knows nothing of reminders sees a crossing it already answered. A
  prompt that tells a subagent's end reads the record first, so a crossing the turn's
  last request passed gives its first line there. usage's after-tool row now names the
  tools `Agent` and `Task`, so turns sends it their input and result, up to 4 MiB, in
  every Claude Code session, and a new `turn` row notes each main-loop turn's end; no
  mark or stop changes.
- A press on a button or a link of the Usage page counts though the page moves it while the
  press is down. The line about a window that fills early arrives a moment after the page
  opens and moves everything under it, and a press on `Add a price for it` just then did
  nothing.
- The model table knows Claude Opus 5.6 and Claude Sonnet 5.6: their prices, Opus 5.6's
  fast tier and their 1M-token windows. Before, a session on either had no context
  window and no restart point, so its context warning never came.
- A session on a model the price table doesn't know is now warned and stopped at an
  estimated mark, from the prices of the model's previous version in the table (else
  standing ratios), instead of running until its window is full. The notice, the stop's
  text and refusals, a scope's warning and refusals and `moxi usage marks` say the mark is
  an estimate, what it rests on, and that `moxi usage prices update` (or a `[[model]]` row,
  once the fetched table is fresh) brings the real numbers. `moxi usage restart-point`
  is unchanged.
- Home's Usage row sends a meter per plan window, for every harness with a main window
  read, and an item per window that fills before it resets, in the shape ui's
  `docs/home.md` sets out; a window of any harness filling early now leads the line and
  needs you, not only one of the harness reported last. `/api/summary` gains `plans`,
  every harness's main windows, and each window its `opened`.
- The index's repair of its carried columns asks the core's store gate first, as a
  schema step does: a checkout that may not upgrade the index is refused before the
  repair writes anything.
- The Usage page's tables draw a line under the header row and between rows, which a sticky
  header or column keeps while it scrolls; the Token kinds rows are divided the same way,
  and the Prices tab's unpriced line is edged.
- `moxi usage accounts` reads each account's sign-in through the status command its
  harness declares, run via `moxi.proc.run`. Usage keeps the last two results, confirms
  a changed tier from an existing configured, detected, or confirmed plan only after two
  agreeing reads an hour apart, keeps the open epoch's windows on sign-in reads, ignores
  provider-plan-id changes alone for epoch closing, and shows configured-tier mismatches
  without rejecting job measurements. A stored signed-out read holds room for at most
  two hours; older reads and unknown sign-ins leave the limits decision unchanged. The
  notice tick refreshes sign-ins at most hourly, doctor and `/api/limits` (`signin_state`)
  show the state, and interface 15 exports `signin_state`, `signin_states` and
  `SigninResult`.
- Usage reads Grok's weekly limit off the `/usage` screen of Grok's dashboard. Once an
  hour (`limits.grok_pull_after_s`, 3600, at least 900) it starts `grok dashboard` in
  the background, off-screen, on a private terminal with Grok's self-update off. It types
  `/usage`, reads the weekly percent and reset, and quits Grok. It sends no prompt and
  starts no session. It starts no Grok process while Grok isn't signed in (no sign-in
  file and no API key), and it skips the read while `grok leader list` shows a Grok
  background service. The reading is stored with source `grok-screen` beside the log
  reader's. It is on by default; turn it off with "Read Grok's limits" on the Settings
  page or `limits.pull_grok = false`. A reader row may now give its own words for any
  outcome, and a row with `terminal` set reads a screen in place of a command.
- An Antigravity conversation another one names is indexed as its subagent under its
  parent: its `parent_session` comes from the listing where its header names none, so
  the parent's session row shows its cost. A row already indexed under the old kind
  takes the listing's kind, agent id and parent on the next pass without being read
  again and without a rebuild, and no request total changes for it.
- Antigravity totals count each conversation's requests apart. A request's key takes
  the conversation's id, so two conversations at the same step and line both count, and
  two copies of one conversation still count once. The first pass after this usage
  moves the stored rows, and the totals rise by the requests that used to share a key.
- `moxi usage limits` and the Usage page read Muse's plan limits from `muse usage
  --json` (Muse 1.5.0 or later): its weekly window, and its shorter window as one row
  with the length Muse gives, or labelled `window` when it gives none. The read turns
  Muse's self-update off for that call and drops `META_API_KEY`. New settings
  `limits.muse_pull_after_s` (600) and `limits.pull_muse` (true); a reply with no usage
  data reads `no-data`.
- The `skills` report, `moxi usage skills --json` and `GET /api/skill-loads` name the
  `harnesses` whose skill loads they count: Claude Code, Codex and OpenCode. Pi's requests
  are in the index and its skill loads are not, so a reader can tell "not counted" from
  "never loaded".
- `moxi usage limits` and the Usage page read Antigravity's plan limits from `agy usage
  --json` (agy 1.5.22 or later): the Gemini group's 5-hour and weekly windows as its
  main limit, and the Claude and GPT group as `5h 3p` and `7d 3p` (on the page,
  "Claude and GPT"). The read sets `AGY_CLI_DISABLE_AUTO_UPDATE=true` for that call. New
  settings `limits.antigravity_pull_after_s` (600) and `limits.pull_antigravity` (true).
- A crossing handler's line (the launcher's "This launch lets you recycle yourself") is no
  longer lost when the handler answers after its 200 ms or raises: a late line goes out
  with the next tool call or prompt, and a handler that raised is asked again, three times
  in all, before one log line says the line is lost. Waiting lines also go out at a prompt.

## 0.2.2 (2026-12-18)

- A harness that chooses its shorter window's length gets one shorter row in
  `moxi usage limits` and on the Usage page: the length of its newest reading,
  or `window` when that reading gives none. Readings of another length stay in
  the store until the history cap prunes them. Such a window is never a room
  key; the rows read the harnesses in `windows.CHOSEN_LENGTH`, which no harness
  joins yet.

- Usage gains the shared runner for a harness's own usage command: a version
  check before every run, the command run in an empty folder beside the
  readings store with a 10-second deadline, readers claimed in the store so
  two callers never run one twice in its period, due readers run side by side,
  and fixed outcome words when a read cannot be had. `moxi usage limits` makes
  its name column as wide as the longest name it prints. No harness reader is
  added yet, so no new command runs.

- A limit rule may set `plan` to the harness whose plan readings it reads. Without it,
  the rule reads the entry harness as before. A cross-plan OpenCode rule can therefore
  read Codex's plan, but it matches the lane's spending only when OpenCode uses the same
  ChatGPT account. Another account, an API key or another provider spends a different
  limit, and Moxi cannot inspect OpenCode's sign-in.
- The stop guard and the worker ceiling cover OpenCode's calls, through turns' plugin: the
  stop each call of the main session, the ceiling each call of a child session. Past a
  latch, the allowlist reads OpenCode's own tools (`allowlist.view`): `bash` with its
  `command` and `workdir`, `write`, `edit` and `read` with `filePath` or `path`, and
  `apply_patch` with `patchText`; comms' MCP tools pass by OpenCode's names
  (`comms_send` and the rest of `stop.OPENCODE_COMMS_TOOLS`). The stop latches an
  OpenCode run at a compaction past its stop mark from sessions' `compaction` marker, and
  takes each tool call, finished request and marker of OpenCode's record once
  (`stop.Rereads`), since sessions hands a changed message on whole again. `hand_in`
  reads OpenCode runs (`SEEN_HARNESSES`), each call in the folder its assistant message
  names.

- The index pass's sweep of Muse, Grok and Antigravity source sessions reads only the
  claims of the sessions it copies, not every claim in the index, so it takes well under
  a second where it took minutes on a large index. A reap's pass sweeps only the
  sessions of the lane it read; a whole pass (the connector's child, a report or the CLI)
  still sweeps every lane. A session already copied is left alone until its claimed
  requests change: one is indexed late, rewritten or claimed by another file, or the
  session's end moves. The readings store gains `usage_jobs.source_mark` for this, so an
  older usage refuses the store once a newer one has opened it, and every source session
  is copied once more on the first pass after the upgrade.
- Usage takes accounts from the core accounts list. Once that list has a row for a
  harness, an optional `[[usage_account]]` row adds only its `id` and `plan`; usage
  ignores the account fields the core owns and the doctor names them as removable.
  Launcher account selection follows the core default and its home-variable rule, and
  usage asks sessions for each account's transcript root instead of keeping a suffix
  table of its own. A legacy `opencode` or `muse` row with a folder home now uses that
  folder itself as its source root, rather than `<home>/opencode/opencode.db` or
  `<home>/muse/sessions`; `antigravity` already used the folder itself.
- The index pass's child writes a flushed step line to its standard error as it reaches
  each step (started, imports done, the pass begun, the pass ended), each with its seconds
  since the child's `main` started and its wall-clock time, and `refresh_usage`'s warning
  for a child it ends past its deadline ends with the last of those lines and the child's
  age at its first step, or says the child wrote none, which means it never reached
  `main`. Its one outcome line on standard output is unchanged.

- Past a stop or worker-ceiling latch, git may now stage named paths without a leading
  `--` and make a new commit with the non-rewriting `-a`/`--all`, `-i`/`--include`,
  `-o`/`--only` and `-m`/`--message` forms. Amend and the other commit options stay
  refused. Hand-off paths may spell a root through an equivalent filesystem alias;
  Windows comparisons also accept extended-length prefixes. Refusals name the accepted
  git forms, or the rejected hand-off path and roots.
- usage reads Pi's sessions. Pi joins usage's harness list, so the index gains a `pi`
  lane (rank 6), the CLI's `--harness`, the page, the connector and the restart point
  take `pi`, and a `[[usage_account]]` row for Pi takes Pi's agent folder as its `home`
  (`PI_CODING_AGENT_DIR`), its sessions under `sessions`. Archive lanes now rank from 7,
  and every pass gives each archive lane's rows the rank its config place gives, an
  unplugged or held archive's too, so no claim moves when the ranks do. A Pi fork's file
  names its parent, so its requests are listed under the parent's session. usage's
  ceiling and stop guards don't run on Pi.
- A session's context and resume read find the session's files by the index on the
  session id on every SQLite version: both reads now name that index. The resume's
  cache-write read chose the index on the harness and source root on every SQLite tried
  (3.45 to 3.54), and the context read did on an older one (3.45 among them). That index
  walks every file of the harness, once for each session a sessions page shows. What the
  reads return is unchanged.
- A Pi fork's copied requests count as carried, as a Claude fork's `forkedFrom` ones do.
  The index's request rows take sessions' per-record carried fact for a Pi request, so a
  read from the cursor that starts past the fork's copy still marks each copied request,
  and the warn-at marks, the stop's fold and the restart point leave a Pi fork's copied
  requests out and count its own, its cache-warming entries among them. A Pi request keeps
  its provider and model id apart, as OpenCode's does, and is priced by its bare id, else
  by `<provider>/<id>`. No usage list names Pi yet, so no pass or page reads a Pi session.
- Tests: the bench's downgrade takes the index back to a real version-1 store, every
  later table, column, index and view gone, and checks it against version 1's schema,
  so the timed upgrade row runs the real migration and gives a reading again.
- A pass no longer deletes the rows another root read. With `CLAUDE_CONFIG_DIR`,
  `CODEX_HOME` or `XDG_DATA_HOME` set for one run, a pass listed that root and deleted
  the usual root's rows as gone. A live lane's pass now changes only the rows under the
  root it lists (for OpenCode, the sessions of the database it lists), leaves the rest as
  they are and counts them as `other_root`, which `moxi usage index` prints on the lane's
  line. Archive lanes are as before.
- An index an earlier build had numbered differently now migrates. A store from version 4
  on without the carried columns gets them, and step 6 adds the source-root columns,
  indexes and view only where they are missing, so a pass no longer stops on a duplicate
  column.
- `refresh_usage` names an index an older usage wrote: its `pass` is `old-version`, where
  it said `not-run`, so the call log says why no pass ran.

- On Windows the index could hold no live file: a file's `st_dev` and `st_ino` there (the
  volume serial and 64-bit file id) can pass SQLite's signed range, and the pass stopped
  with "Python int too large to convert to SQLite INTEGER". Such a number is kept as the
  signed number of the same 64 bits, so reuse compares it as before.
- On Windows the worker ceiling's path rule let no hand-off through: a path under a
  hand-off or work root was tested with `/` only. It reads paths by this system's rules
  (on Windows `\` divides and case doesn't count). A directory, a `git add --` path or
  a listed command's `<handoff>` path in a Bash command may be written in Git Bash's
  drive form (`/c/Users/...`), which is read as the drive path it names; it was resolved
  as a folder `c` on the current drive and refused, so an agent on Git Bash was refused
  its own hand-off commit.
- The stop has a commit switch: a marked launch stamped `MOXI_USAGE_STOP_AT_COMMIT=1`
  latches at its first commit after its warn mark. The guard reads the worktree's `HEAD`
  before each call and compares it with the read before the first call of the request
  that crossed the mark. A `[[ceiling.scopes]]` row's `stop_at_commit` (default false)
  does the same for a scoped agent. Module interface 13 adds `STOP_AT_COMMIT_ENV`.
- Usage accounts now provide launcher-safe home selection, and interface 12 brackets
  queued runs with durable, account-scoped passive observations. The doctor prints the
  canonical usage store and checks the launcher's last observation.
- The stop runs on Codex too: past its stop mark a Codex session keeps git's wrap-up
  forms, its notes through `apply_patch`, comms' tools and the stop's commands, and is
  refused the rest.
- A stopped session may also write its `.md` notes in the round folder its launch stamps
  as `MOXI_USAGE_STOP_ROOT`, when that is an existing folder, and run the commands
  `stop.allow_commands` lists (none by default). A listed command's new word
  `<work-paths>` stands for one or more paths under the folder the command runs in.
- Module interface 11 adds `STOP_ROOT_ENV`, `hand_in`, the hand-in steps a run's record
  shows with each step's own limit, and `stop_state`, whether a run has passed its stop
  mark.
- A `[[notice]]` row takes `tell_queue_owner` (default false), which adds comms' queue
  owner (`[policy] queue_owner`) to its recipients and counts as the one recipient a row
  needs. It goes through comms' interface 5, so the `comms` extra now asks for
  moxi-comms 0.3.2 or newer; against an older comms such a row's firing is recorded and
  sent to no one.
- Live warn and stop marks are capped at 90% of each session's reported context window,
  or its model-table window when none is reported. A hard mark uses that bound even
  before the calls give a restart point. The stop guard reads each Claude record forward
  before every call and latches on a hard-mark request or a compaction past the warn
  mark, without waiting for the after-tool listener.
- The worker ceiling accepts empty-by-default `[[ceiling.scopes]]` rows. A row matches
  from a line's start in an agent's first prompt and gives that agent live `<k>x` warn
  and stop marks, its hand-in commands, and an optional existing absolute hand-off root
  captured as `root`. Unmatched agents keep the fixed token-growth rule.
- The token index keeps skill loads. The pass asks sessions for its `skill_load` records
  beside the requests and keeps them in a new `loads` table that follows its files: held,
  replaced and deleted with them, and each load's id counted once by the same claim as a
  request, with a copy the harness marks never the one counted and a copy still waiting
  for its outcome listed after the row that has it. The index moves to version 5; the
  first pass after it, and after sessions raises the version of `skill_load`, reads every
  transcript again.
- `moxi usage skills` and the `skills` report (interface 10, with `skills_answer`) count
  each skill's loads in the last 30 days, once per skill per turn per agent, with the
  sessions that loaded it, and say whether every transcript in the window was read, and
  what was not, by code (`index`, `root`, `held`, `unread`, `old`, `compressed`, `kept`,
  `archived`, and `unsure` for the records it could not tell). The page server answers
  the same at `GET /api/skill-loads?tz=`, with `running`. A Codex agent that opens a
  listed `SKILL.md` to review it counts as a load, as Codex records it like a use; the same
  review in another harness does not. usage now needs moxi-sessions 0.2.11, the first
  that serves `skill_load`.
- A pass writes when it started into the index before it reads, so a reader can tell a
  pass that runs now, or one that stopped short, from the last whole one.

- Every time usage shows follows the core's time zone and clock settings: the limits
  reset and fill words, the marks and doctor moments, the requests clock, the day
  reports are cut in, and every time on the page, through the shared formatter. Days
  typed back (`--since`, `--until`) accept the forms the formatter prints, such as
  `Nov 5` or `today`, besides a compact day (`20261105`) and a time
  (`2026-11-05T10:00`); under `--utc`, `today`, `yesterday` and `tomorrow` are UTC's days.
  A report's footer and the page's answers name the zone days are cut in, and the Windows
  tab names its weekdays short (`Sat to Fri`). This needs moxi-ui 0.2.9 or newer for the
  page.
- `refresh_usage`'s text shows its times and today's date in the core's clock and forms
  (`9:35 PM`, `Fri May 15 11:00`, `Today, May 12`). Its structured value gains a field
  ending in `_shown` beside each time and day the text shows (`resets_at_shown`,
  `full_at_shown`, `read_at_shown`, `day_shown`), written when the answer is built; the
  UTC fields are as before.
- The page needs moxi-ui 0.2.9, the first whose meter draws several ticks and the first
  with the kit's tabs, switch, popover and spark it is built from, so the `ui` extra asks
  for moxi-ui 0.2.9 or later. An older meter drew no mark ticks on Sessions.
- The dearest-sessions line and the page name session harnesses from the core harness
  table. The plan-limit lines keep their plan names.

- Module interface 7 publishes `STATE_HOME_ENV` (`MOXI_USAGE_STATE_HOME`), the locator
  that moves the index, readings, marks, worker-ceiling markers, stop latches and restart
  point together while leaving usage's data and config roots shared.
- Limit notices run every five minutes when `notices.enabled` is true. Each `[[notice]]`
  row announces a current window mark once per period or a used window's reset, through
  comms' teller under the reserved name `usage`; recipients may be named directly, be
  every live agent or be the policy directors, with an optional non-interrupting copy
  that says who was reached. Firings and delivery outcomes are kept for eight days in
  `STATE/usage/notices.json`, written before delivery; comms retries offline and
  cache-unread sends for an hour. Without the optional `comms` extra, firings are still
  recorded and sent to no one. `moxi-usage-notice --dry-run` prints the delivery check
  and records and sends nothing. `moxi doctor usage` reports every notice delivery state.
- The package metadata names Linux, macOS and Windows as the systems CI covers.
- A reset limits window that newer readings of the same harness and limit no longer name
  now reads `not reported` with its last-report time. It no longer ages the harness's
  whole limits line, while room rules still count it as a reset window at 0% used.
- Chart grid lines and empty heat cells now paint with the quiet `track` theme token.
- Internal: the harnesses usage reads are named once, in `moxi_usage.harnesses`, and every
  list of them (the `--harness` choices, the page's query values, the connector's, the
  latches') reads from there; nothing a user sees changes.
- A Grok Build or Muse Code session's model now gets its context window and, where the
  maker publishes one, its price. The lookup tries the `xai/` and `meta/` prefixes after
  `anthropic/` and `openai/`, so the bare ids these harnesses record (`grok-4.7`,
  `muse-wonder-1.0`, `muse-spark-1.3-contributor`) find the Grok and Muse rows the LiteLLM
  snapshot already carried. The supplement adds what the snapshot lacks, each row with its
  source and date: `grok-4.7-build` (what Grok Build records for Grok 4.7, $2 / $0.50
  cached / $6, $4 / $1 / $12 from 200k prompt tokens) and `grok-4.7-build-fast` (Grok 4.7
  Fast, $4 / $1 / $12, $6 / $1.50 / $18 from 200k), both with a 500,000-token window, from
  xAI's docs; `muse-ember-1.0` ($0.10 / $0.004 / $0.50, $0.30 / $0.012 / $1.50 over 200K,
  1,048,576-token window) from Meta's docs; and `muse-wonder-1.0-contributor`, Muse Code's
  Contributor-mode Muse Wonder, with its 1,048,576-token window and no price, since Meta
  publishes none. Muse Wonder Full has no published id or window and stays unknown.
- `refresh_usage` now renders its text from its structured value alone. The value gains
  `history_days` and `own_zone`, and usage publishes the tool's render for the
  connector contract check.
- The page is rebuilt as tabs: Overview, Windows, Sessions, Projects (Folders without
  projects) and Prices, a tab for each session you open (`+ Open…` or `/`), and Compare
  for two of them. The one-column page, its filter line, its chart and its sections that
  opened in place are gone; each piece of it now sits on the tab of its subject. A meter
  at the strip's end shows the leading window (the harness with the newest reading, its
  week when fresh, else its 5-hour) on every tab but Overview; a band above the strip says
  what went wrong with the index, with `Read again`, or which window fills before it
  resets, with `See the pace`; and a status line at the foot says when the sessions were
  read, with `Read new sessions`, the price note and the keys. Overview leads with the
  plan limits: the leading window's percent left, reset and fill times, its burn-up curve
  with a fan of paces you can pick from, a line for each other window, then this window's
  cost and its trend, what needs a look, what the rest of the window buys, and the history
  (the daily chart by kind, model or project, Token kinds, the last 13 windows as a
  calendar, and the window's dearest sessions). With no fresh window it leads with cost.
  Windows has a bar a window, the calendar, an inspector for the window picked and the
  53-week map. Sessions lists this window's sessions, those running now, or a range, with
  a harness switch, project and model selects, `Find a session`, a sort on each column,
  rows read 500 at a time as you scroll near the end, a row cursor on `j`, `k` and the
  arrow keys, and two checked rows to compare. Prices holds the rates, the Models table,
  `Find a model`, `Check against a bill` and `Details`. A session's tab has its requests
  and context, its restart point, where its cost went and its subagents. The old addresses
  still open what they named: `models` opens Prices at the Models table, `kinds` opens
  Overview with Token kinds open, and `limit/...` opens Overview with that window's
  working.
- A model with no price can be priced from the page: `Add a price for it` on Prices, or
  `Price it` under Overview's `Needs a look`, opens a form of its five prices that saves one
  exact `[[model]]` row of your own to usage's config, through the page server's new act
  `POST /api/model-price`. `Fill with <model>'s prices` fills the form from the priced model
  with the most tokens in the last 30 days, or another priced model of the range, and
  saves nothing. A refused save shows the reason, and an edit made to the config between
  the read and the write is refused with `the config changed; try again` rather than lost.
  Once saved, the page reads its figures again and the model shows priced.
- Prices covers a range of its own, picked from the menu Sessions and Projects have, the
  last 30 days until you pick another: the unpriced line, the rates, the Models table and
  `Check against a bill` all follow it, so cost by model over 90 days, all time or two days
  of your own is still there.
- An index with no request says `Usage hasn't read any sessions yet`, names the harnesses
  usage reads, and offers `Read sessions now`; with no index, Overview alone gives `moxi
  usage index` to copy.
- The line that a total is not whole is on Sessions alone and reads `These sessions'
  total is not whole: …`, from the list's own total, so it follows the chips and the find.
- On a page narrower than 880 px the meter takes its own line under the strip, and the
  tabs scroll inside it. At 720 px and narrower Overview stacks in its order, Sessions
  leaves out Started, Active, Requests and Output so each row keeps the session and its
  cost, and a session's tab stacks its head. Windows' bars and the 53-week map scroll in
  their own box, opened at the newest end. Nothing scrolls the page sideways at 390 px.
- The page draws only in the theme's colours, in both palettes by day and by night: the
  accent only on what you can click, bad news in the theme's warning colours, cost classes
  and models in its series colours, and fields, selects and check boxes in its colours
  too.
- New reads of a window for the page: `/api/readings` (the current period's readings, the
  newest percent, the recent, day and window paces and the percent an hour that would use
  the rest by the reset), `/api/per-percent` (what a point of the window cost on this
  machine, typical and over its climbs, and what the points left buy) and `/api/periods`
  (the window's last periods, each harness's spend over each, whole and up to the point
  the current one has reached, with each harness's usual). Each refuses a window with no
  fresh reading, writes nothing and makes no pull.
- A session's `context` carries `resume`: what a cold resume would pay to write the
  context to the cache again, at the 1-hour write price when more than half of the main
  file's cache writes were at the hour, else the 5-minute one, null with its reason when
  the model has no such price.
- The page draws each session's own 1×, 1.5× and 2× restart marks: a tick at each on
  Sessions' context bar with `past 2×` (the highest mark passed) beside it, a line at each
  on a session's context curve with `passed 2×` where the context went over the highest,
  and under the chart where its context ended against its restart point; Compare draws
  both sides' marks and says which is past its 2× mark. Overview's `Needs a look` puts
  first the sessions running now past their 2× mark, with `cold` and the resume cost
  where cache says one went cold, and `Compare them` for two. A session whose restart
  point gives no marks has none drawn.
- `/api/sessions` rows sent and `/api/session` carry `marks`, the session's own restart
  point's marks worked out from its main agent's requests in the index as
  `/api/restart-point` works them out, with `marks_reason` when there are none.
- `/api/sessions` finds sessions by `q` (a typed name, folder or project key, 2 to 200
  characters) and sorts by `context`, both over every session of the range. `since` and
  `until` take a time with its offset as well as a date. The sessions module is asked for
  names in chunks of 200, so an answer of more than 200 rows is named too.
- Interface 5 is interface 4 plus `readings`, `per_percent`, `periods` and
  `session_resume`, each answering as its route does.
- `room()` says whether a harness has room under a limit rule, and `moxi usage room`
  prints that answer. It exits 0 when there is room, 1 when there is not, and 2 when the
  rule's shape is refused. A rule is marks (a window with a percent or a pace), wrap
  marks (a percent) and `when_unknown` (`wait` or `go`, wait when left out), given as a
  mapping or a `Rule`, and either is checked by the same shape rules. No marks is
  room. A harness with no reader, or a main window its reader does not give, is no room.
  A percent mark is over at its percent, a pace mark only above its line, and a window
  that has reset is under either, however old the reading. A stale reading under its
  mark is left to `when_unknown`. Wrap marks use the same test. Interface 6 is interface
  5 plus `room`, `rule`, `check_rule`, `windows` and their types. usage offers
  interfaces 1 to 6.
- A limits reading's age counts from the last report of its figures. The readings store
  keeps that time in `seen_at`. A Claude result that repeats the session's newest figures
  moves `seen_at` forward and stores no new row. `limits()`, the room answer, the usage
  page and `refresh_usage` all count from it. `refresh_usage` still marks a reading stale
  after 10 minutes.
- `limits.max_age_s` (900 seconds) is how long a reading stays current for the room
  answer. A reading older than that, with its reset still ahead, is stale.
- `moxi doctor usage` gains a `windows` row. It names each main window a reader gives and
  whether the readings store has read it within `limits.history_days`, and does not
  create the store. It is ok whichever windows have been read, since a harness the user
  doesn't run or a window an account never reports is no fault; it warns only when the
  config or the store cannot be read.
- The warn-at mark counts a line as said only once its answer is back in turns' hands in
  time. turns now hands the after-tool event its `deadline`; with less than 50 ms of it
  left, the listener answers nothing, keeps the notice armed and keeps the waiting lines,
  so the next call says them instead of the answer being dropped and the notice lost. A
  crossing's handlers still run once and a stop's latch is still written at once; their
  lines (the handlers' and the stop text) join the waiting lines when the answer can't go
  out in time. Waiting lines are kept in the session's marks file beside the fired marks,
  so a restarted endpoint still sends them, at most 4,000 characters of them, the newest,
  with one line saying how many older ones were dropped. An event with no `deadline`, from
  an older turns, is answered as before.
- A Claude row whose readings share one reset time shows the newest reading. A higher
  percent wins only among readings observed within 15 minutes of the newest
  (`limits.TIE_WINDOW_S`), so a weekly counter cleared mid-window no longer leaves the
  row stuck on its old number.
- The doctor's `turns` row, `off` while turns is not installed, now says so in a
  field of its own: `moxi doctor --json` writes `"needs": "turns"` on it. Its words
  are unchanged. usage needs moxi 0.1.10 or later.

- The restart point is worked out live, in each session, from its own calls: the main
  session and each of its agents take S, P, g, w and r from their own requests as they
  come, g blending a shipped starting growth of 1,500 tokens (counted as 10 calls) with
  the reader's own. So a fresh install warns from its first session, and every reader is
  warned at its own point. The starting growth, its weight and the prefix share are
  constants in `thresholds.py`, not settings. A mark is unavailable, with the reason, when
  the model table can't price the model or no call states its cache read.
- The warn-at listener reads each reader's new requests from a cursor and folds each one
  once, catches up on a long file over several calls without firing, and re-arms a fired
  mark below the threshold it fired at. Its floor is now halfway from S to the lowest
  armed mark, and 0 while catching up, before a cycle's fourth call and from a compaction
  or a clear until the next read after it; turns 0.2.10 begins a read of its own for such
  a `ready` and hands the after-tool event its `deadline`, so the `turns` extra now asks
  for moxi-turns 0.2.10 or later.
- `moxi usage restart-point SESSION [--agent ID] [--harness H] [--json]` prints a
  session's own restart point: its numbers, the restart interval and each mark. Without
  SESSION it prints how a restart point is worked out. `marks SESSION` shows the same
  live thresholds the listener fires on. Interface 4 is interface 3 plus
  `session_restart_point` and its `SessionPoint`.
- The measure of past sessions is retired: `restart-point --measure` and `--days`, the
  `moxi-usage-measure` timer, the doctor's `restart_point` row, the population rows and
  the borrow table are gone. The settings `restart_point.days`,
  `restart_point.interactive_only`, `restart_point.interactive_originators` and
  `restart_point.measure_weekly` are retired: a config that still sets one keeps working,
  `moxi config check` lists it, and `moxi config set` refuses it.
  `STATE/usage/restart-point.json` is no longer written or read; you may delete it, and
  `moxi uninstall --purge` still removes it. Interface 1's `threshold(...)` answers
  unavailable with "the measure of past sessions is retired; ask session_restart_point",
  interface 2's `restart_point()` has no document and no rows, and `Threshold` no longer
  carries `fallback` or `borrowed_from`.
- `GET /api/restart-point` takes `harness`, `session` and an optional `agent` in place of
  `model`, and answers `{harness, session, model, marks, reason}`: the session's restart
  point worked out from its own requests in the index (every request of its file, a
  fork's carried-over ones included), `marks` a `{mark, tokens, reason}` each for 1x, 1.5x
  and 2x. A session's tab shows all three, `Restart point 115k · 1.5x 220k · 2x 292k for
  this session`, and `past 1x`, `past 1.5x` or `past 2x` for the highest one the session
  has reached.
- `refresh_usage`, a tool for the Claude apps through the connector, behind a new
  `connector` extra and the `usage` entry of `moxi.connector.providers`. It answers each
  plan window's percent used, reset and fill time, and today's estimated cost, with how
  old each figure is: times in UTC in the structured answer, which names the zone at its
  top level (`zone` and `utc_offset`) so the model can give them in it, and in that zone
  in the text. The zone is the one every Moxi time is shown in, by its IANA name, so a
  time past a daylight-saving change reads at its own offset; usage now asks for moxi
  0.1.12 or later, for `moxi.times`. Only where the machine names no zone is it the name
  the system gives its own. It reads through `limits` with no pull and the
  `daily` report, after running the index pass when the last one is over 10 minutes
  old (in one child process of the connector's Python, never in the connector's own
  process, cut off 12 seconds after the call began and ended 2 seconds after that if it
  still runs, `busy` without waiting when another pass runs). It names today's three
  dearest sessions from the `sessions` report, each name and folder
  through secrets' chat redaction with paths cut to their last part, which a new
  `secrets` extra installs (`moxi-secrets[personal-data]`) and the `connector` extra
  brings with it; without the redaction the sessions are left out and the rest still
  answers. Every other string it sends is a number, time, fixed word or id. It
  adds `limits` and `index` rows to `moxi connector status`.
- A `project-facts` component for the Projects page: each project's cost today on its
  row, the opened project's `Cost` row (today, 7 days, 30 days) linking to Usage, and
  each folder in no project with its 7-day cost. Usage takes the address
  `project/<key>`, which opens Sessions over the last 30 days filtered to that project.
- The stop. A launch with a stop mark stamps `MOXI_USAGE_STOP_AT` (a multiple `<k>x`) and
  `MOXI_USAGE_STOP_HANDOFFS` (its handoff folder). The warn-at listener's third purpose,
  `stop`, fires the first time the main session's context reaches the mark: it writes a
  latch under `STATE/usage/stop/` and adds the stop text as one line. The latch never
  re-arms and outlives the endpoint; the doctor's `marks` row sweeps it after
  `marks.max_age_days`. A new guard, `usage.stop`, runs on Claude in a session whose
  launch stamped a stop mark, and once latched refuses every main-loop tool call but
  wrap-up (git's wrap-up forms, `.md` notes in the handoff folder, `moxi repo rules`,
  comms, `moxi launcher handoff dir`, `moxi launcher relaunch --self --handoff FILE`,
  and Claude's `Skill` and `ToolSearch`, whose loaded tools are judged when called) with
  `stop.deny_text`, a new setting. `Skill` loads only a skill that runs inline: one whose
  file is found and sets no `context: fork`; a forked skill, or one with no file found,
  is refused. A plugin's skill, `<plugin>:<name>`, is looked for only in that plugin's
  installed copies, and is refused when the plugin isn't found.
- A mark may be a multiple `<k>x`, k a decimal of at most two places and at least 1:
  `threshold` works it out on the same equation as `1x`, `1.5x` and `2x`, and
  `cost_multiple` reads its k. Interface 3 is interface 2 plus these and the stop's two
  stamp names.
- The allowlist's word `<handoff>`, in a listed command, stands for a `.md` file's path
  under a hand-off root, held to the hand-off file rule.
- The worker ceiling's allowlist reads shell text through turns' shell reader
  (`read_shell`) in place of a lexer of its own. It refuses and allows the same commands
  with the same reasons; `lex` keeps its signature, `AND` and `Refused`. `read_shell`
  came in moxi-turns 0.2.8.
- Where the launcher module is installed, the page reads its `/api/running` (and follows
  its `running` topic) and matches each session to a running launch by harness and
  session id. A matched session with no typed name is named by the launch, and the line
  under its tab's head gives the effort it was launched with. Without the launcher, or
  while its read fails, the page reads as before.
- `marks.default` is gone: a session with no `MOXI_USAGE_WARN_AT` stamp gets no notice,
  whether the launcher started it with no `warn_at` (a Codex launch that sets none) or
  did not start it. Nothing reads a config default; the key is retired, and a config that
  still sets it is refused, saying to set `warn_at` on the launch instead. `moxi usage
  marks` says `marks from nothing` where it said `marks from config`, and
  `mark.config_default` is removed.
- The warn-at notice reads `context 412k: past the 1x mark for <model>`, the context in
  thousands rounded halves up, in place of `context 412,330 passed the 1x restart point
  (398,112) for <model>`. A crossing handler's line on the same call is appended to the
  notice after `. `, so the model sees one line; a crossing on a call with no notice keeps
  its line on its own. `notice_line` takes `(tokens, mark, model)` and `thousands` is new.
- `Find a model` sends its search through moxi-ui's `readLater`, so the page root's
  `data-reading` mark counts the search from the keystroke until its matches are drawn,
  and a test's press waits for them. A user sees no change. The `ui` extra asks for
  moxi-ui 0.2.8 or later.
- On Windows usage depends on `tzdata`, so a zone named by its IANA name (`Europe/Paris`)
  resolves there: Windows has no IANA time zone database of its own for `zoneinfo` to
  read.
- Every fast tier in the shipped model table carries its own cache prices, read from
  Anthropic's pricing page (platform.claude.com/docs/en/about-claude/pricing) on
  2026-11-21: Opus 5.5 fast cache reads $0.40, 5-minute writes $10, 1-hour $16; Opus 5 and
  Opus 4.8 fast $1, $12.50 and $20. Opus 5.5's fast cache reads were filled at 0.1x the
  fast input price ($0.80), where Anthropic charges 0.05x; it is the only price that
  moves. Fable and Mythos 5.2 already carried theirs.
- While a tab's new reads are out, after a filter or the range is changed or a pass
  finishes, what the tab showed stays drawn as it was, faded, and each part is drawn anew
  as its read answers. It was gone, or read `Reading…`, until then.
- A move to another tab of the page, or into a session's subagents, adds a history entry,
  so Back returns to the view that was open before: from a session's tab opened from
  Sessions, to Sessions. The page rewrote its address in place, so Back left it. Opening
  a window's working, the Token kinds line or the Models table still rewrites the
  address in place.
- Under Tokens each of Overview's daily charts has its own table: `Cache reads` with a
  Cache read column, and `Billable work` with Input, Cache create and Output, in the
  order its chart stacks them. One table held all four classes.
- Each of Overview's daily charts has its own `Table` beside its name, which switches
  that chart alone; the chart by cost keeps its name over its table. One `Table` beside
  the sentence switched every chart of the group.
- Overview's daily charts and the 53-week map on Windows show their chart again, not
  their table, each time the page draws them again: on a new address, range or filter,
  and after a pass. A table stayed in a chart's place until its `Chart` was clicked.
- A cost in a table that is not whole is marked in its own cell: a dim `*`, why on hover,
  and `, not whole: <why>` in the cell's text for a screen reader; on Sessions and
  Projects the cost reads `at least`, why on hover. No table has a `Not whole` column
  now, where Sessions, Projects or Folders, Models, the chart's table and `Check against
  a bill` had one; the table of Overview's daily chart marks the day's cell. `Check
  against a bill` names a price group's rule (`long-context`) in its Priced by cell,
  where the `Not whole` column held it.
- The token index moves to version 3 and keeps the prompt ids of each Claude transcript,
  a prompt that drew no request (`/exit`, `/clear`, another local command) included. A
  session's `turns` in `/api/sessions` counts a Claude session's prompts from them, where
  it counted only the prompts that drew a request; Codex and OpenCode sessions count
  their turns as before. The first pass after the upgrade reads every Claude transcript
  again from its start, about as long as `--rebuild` takes over them; Codex and OpenCode
  are not read again. A transcript that pass can't read, such as one on an offline
  archive drive, keeps its old count until it is read. An older usage can't open a
  version 3 index. usage now requires moxi-sessions 0.2.10, the first with
  `Batch.prompt_ids`.
- The table of Overview's daily chart lists its periods oldest first, where it listed
  them newest first, and has the day and a column per part of the chart, with no Total
  column (the harness's own cost went with it). A day reads as its date (`2026-11-08`,
  where it read `Nov 8`), and a part with nothing that day reads `$0.00`, where its cell
  was blank.
- Overview's daily chart by cost is named `Daily estimated cost — by class` or `— by
  model`, and By model the line under it says `Per-model dollars, straight from the
  index.`
- The 53-week map on Windows names a day by its date: `2026-11-03: 1.75 USD` for a reader
  that cannot see its shade, `0.00 USD` for a day nothing was used, and `2026-11-03` in
  its hover and its table, where it wrote `Nov 3 2026` and `nothing used`.
- `/api/sessions` takes `top` up to 500, where it took 200. Rows of one value sort by
  session id then harness in either direction, where they kept the order by cost (then
  tokens). A session with no turn id counts 0 `turns`, where it had none.
- The 53-week map on Windows follows no filter and is drawn even when no day of the 53
  weeks was used. Every day is a button, not only the used ones; weeks are a fixed 13 px
  apart, where the pitch shrank to fit; every month is named; each day's hover gives its
  cost, its tokens and its token classes (at 0 on a day nothing was used), where a day
  nothing was used gave its cost alone; its table lists the days that cost something, and
  a used day whose cost is not whole, oldest first, where it listed every used day. It is
  named `Daily estimated cost — trailing 53 weeks`, and its line names the time zone of
  its days.
- Overview's daily chart splits By model as well as By kind. By model the chart by cost
  is stacked by model, the six that cost most in the range each in a series colour of its
  own and the rest as one `Other` part. The chart's table follows the split: a column per
  token class By kind, where it had a column per model, and a column per model By model.
  Under Tokens the split is off.
- The page names the token classes Input, Cache create, Cache read and Output (legends,
  hovers, table heads and the Token kinds rows), where it said Fresh input and Cache
  write(s), and a table's column of dollars reads `Est. cost`, where it read `Cost`.
- `moxi usage context` with a session or agent it cannot find, or a session more than one
  harness holds, prints one line on stderr and nothing on stdout, `--json` included, and
  exits 2 as before; it used to print `context unknown: <why>` (or `"found": false`) on
  stdout. A session in more than one harness is named with the path of each record.
- The line a subagent leaves for its parent cuts the agent id to eight characters and `…`
  (one character), not `...`.
- Overview's daily chart by cost stacks each bar by token class (fresh input, cache
  write, cache read, output), each part the class's own dollars from `/api/terms` by the
  chart's period, under a legend, with every class on hover. By tokens it draws two
  charts: `Cache reads` alone and `Billable work` (fresh input, cache writes, output)
  stacked, each with its share of the range's tokens.
- Windows has a 53-week map: each day's estimated cost over the 53 weeks to today, in
  five shades set by the quantiles of the days that cost something. A day is a button
  that opens Sessions over that day; `Table` lists the days.
- A report's `project` and `work_dir` each take one key or a sequence of them, and keep
  the files any of them matches; several go out in `filters` joined by `, `. The page's
  report routes take several projects or folders in `project` and `folder`, one to a
  line. `/api/sessions` takes `sort` (`cost`, `tokens`, `requests`, `fresh_input`,
  `cache_write`, `cache_read`, `output`, `started`, `active`, `turns`, `subagent_share`,
  `project`) and `order` (`asc` or `desc`), and pages with `top` and `skip` in that
  order. Its rows carry `turns`, the distinct turns of the session's main file, and
  `subagent_share`, the part of the session's cost its subagents ran up.
- The `sessions` report's rows carry `turns` and `subagent_cost`.
- `moxi usage context SESSION` with no `--harness` asks every harness and refuses a
  session more than one holds, naming them, where it took the first. It exits 0 whenever
  it names the context's state, `context unknown` included, and 2 for a session or agent
  it cannot find or a session in more than one harness; it used to exit 1 for any unknown
  context. `Context` has `found`, and its JSON a `found` key.
- `moxi usage restart-point --measure --days N` measures over the last N days this once;
  `restart_point.days` stays the window of every other measure. N below 1, or `--days`
  without `--measure`, exits 2.
- The worker ceiling's default warning and refusal carry the wrap-up recipe: commit with
  one `-m` in single quotes and no heredoc, `$` or backtick, get the commit line from
  `moxi repo rules`, put every trailer in the last paragraph, and return a
  `CEILING HANDOFF` block. `ceiling.allow_commands` defaults to `moxi repo rules`, the
  command the refusal names; it used to start empty.
- A command in `ceiling.allow_commands` is allowed past the worker ceiling only whole: a
  command with a word more or fewer is refused, where any words after an entry used to
  pass. A word written `<...>`, such as `<key>`, stands for one name word, so an entry
  can allow one argument and no more. An entry that relied on trailing words needs a
  `<...>` word for each.
- Every setting carries page fields, which `moxi config usage show --json` prints and
  the settings page draws: a plain label, a line where the label can't carry it, the
  unit of each wait, age and token count, seven settings shown first (the default
  warn-at mark, the worker ceiling and its two numbers, the Claude Code folders to read,
  the weekly restart-point measure and the price table's age), the rest under Prices,
  Reading, Limits, Marks, Restart point and Worker ceiling, and a can-hurt mark on
  turning the worker ceiling off. usage needs moxi 0.1.9 or later.
- The chart on a session's tab measures the words it places after the plot (`a request`,
  `window` and the last context) in the face the page draws them in, and ends the plot
  where the widest still fits, so they stay inside the chart in any font. A compaction's
  word turns to end at its line by the same measure.
- Public names renamed for the naming rules (callers passing the old keyword or reading
  the old name must change): `moxi_usage.api.report`: `folder` is now `work_dir`. The
  CLI flag `--folder`, the page's query parameter and the report's JSON filter key stay
  `folder`.
- usage has a row on Home in the browser UI shell, the `row` component (`<moxi-usage-row>`,
  order 300). It says on one line how full the main 5-hour and weekly windows of the
  harness read last are, when the 5-hour one resets and today's cost:
  `Claude 5-hour 49%, resets 21:34 · weekly 60% · today $19.54`, with `read 19:08` at the
  right. A window that fills before it resets takes the row, set heavy, and the row then
  needs the user (40 on Home's scale): `Claude weekly limit fills tomorrow 17:51, resets
  Wed 23:58 · today $19.54`. A cost with an unpriced model reads `$19.54+`; with no window
  read the row is the cost alone, and with neither there is no row. It reads its route
  when it is shown and every 30 s while the window is visible. The row is a link to the
  usage page.
- A new read, `GET /api/summary`, the row's: `{now, limits, cost}`. `limits` is the
  harness whose fresh main windows hold the newest reading, with each of those windows'
  percent, reset and `full_at`; `cost` is today's dollars over every model and whether
  they are whole. It never pulls a Codex reading through turns, so it never starts a
  Codex app-server; it says what the readings store and the newest rollout hold. It is
  the one route of usage the gateway serves, so the row shows on the phone too; it
  carries numbers, times and a harness's name, nothing that can hold a path or text.
- usage announces a status line segment, `moxi_usage.segment`. Its `from_input` reads
  the `rate_limits` Claude Code hands its status line command and shows each window as
  `5h:42% 7d:61%`, `5h:reset` once a window has reset, with a window that has no percent
  left out; green under 50%, yellow from 50%, red from 80%. It reads no file and records
  nothing, and shows nothing when the input has no `rate_limits`.
- The window rules (each Claude kind's window, a row's label and its state) move into
  `moxi_usage.windows`, which imports only `math`, so the segment loads without the
  readings store. `readings` and `limits` import them back, so every name is where it
  was and nothing behaves differently.
- The shipped model table prices `claude-fable-5-2` and `claude-mythos-5-2` ($8 / $40,
  cache reads $0.20, 5-minute writes $10, 1-hour $16, fast mode $16 / $80) and
  OpenCode's free `big-pickle`, `minimax-m3.1-flash-free` and `space-bunny-free` (at 0),
  each a supplement row with its source and date, where their tokens were unpriced. The
  LiteLLM snapshot is the same, so no other price moves. A Fable or Mythos session now
  gets its own read and write multipliers; a free model still gets no restart-point row,
  since its input price is 0.
- A model named in `thresholds.BORROWED_ROW` that has no measured row of its own for a
  population uses the named model's row for it: `claude-fable-5-2` borrows
  `claude-opus-5-5`'s, so a Fable session gets warn-at marks before it has the 20 files a
  row needs. Only S, P and g are borrowed; `r` and `w` come from the model's own prices.
  Its own row wins once the measure writes one. A `Threshold` names the lender in
  `borrowed_from`, as do `/api/restart-point` and `restart-point --json`; `restart-point`
  prints the row as `borrowed from claude-opus-5-5` and the thin line adds `borrows
  claude-opus-5-5's row`; an unavailable reason says when the row was borrowed.
- Windows' bars, and Overview's stacked daily bars, are drawn in the palette's full series
  colours; past periods are no longer dimmed. The picked window's bar carries an outline
  in the accent instead, drawn around the bar so it crosses neither its figure nor its
  percent.
- Windows' inspector is a framed panel, on the raised background with a strong border,
  its section headings heavier.
- Sessions' first column is set in from the edge of the rows' box, so a row's check box
  and the row cursor sit inside it.
- Projects' charts follow the range select: the range's dearest places, by day, or by
  month past 92 days and for All time, with the range in the heading and in each chart's
  figure. They used to cover the last 30 days whatever the range.
- Projects' table keeps inside its column at any width: its figures take the width their
  words need, and a place's name, cut with an ellipsis, takes what is left.

## 0.2.1 (2026-11-10)

- usage's page is drawn anew, as one page with no tabs and no heading of its own.
  - The plan limits lead: a group per harness with a window read, a row per window with
    how much is used in words, a thin line with a tick at how much of the window has
    passed, when it resets and when it fills, and a warning line while any limit fills
    before it resets. A window whose period has ended is one dim row. A row opens in
    place, with the window's readings, why it has no fill time, and the sessions that
    used it since it opened.
  - Cost gives today, the last 7 days and the last 30, each beside the period before, and
    today's two dearest sessions.
  - The filter line holds Range (now with Today, From … to … and All time, each range
    with its figure), Project or Folder, Harness and Model, and Cost / Tokens. The chart
    is by month only for All time and a range over 92 days.
  - Sessions, Projects (or Folders), Models, Token kinds and Prices are each one row that
    opens in place. Sessions shows the week's ten dearest, `Show` for more and the days
    before as `Earlier`; a session opens in its row, with its subagents and one agent's
    requests. Token kinds says what caching saved, as an estimate. Prices holds `Find a
    model`, `Check against a bill` (the Reconcile table) and `Details`. Each opened
    section but Token kinds and Prices ends with `Table`, its rows with every figure
    their read carries.
  - A session is shown by the name typed for it, else by its folder and start, never by
    its id; a title the harness made up is no longer shown as its name.
  - The foot says when the sessions were read, the files by harness and `Read new
    sessions`, and under it what the figures leave out: a harness not read, files held
    back, a total that is not whole, a read that failed.
  - Addresses: `limit/<harness>/<limit_id>/<minutes>`, `sessions`, `sessions/<harness>/<id>`
    and its `/<agent>`, `projects` or `folders`, `models`, `kinds` and `prices`. The page
    rewrites its address in place, so Back leaves it. `daily`, `terms` and
    `session/<id>` are gone.
  - Left out from the old page: the tabs and the heading; colour for bad news, including
    the meter colours at 75% and 90%; a decimal on a percent under ten; cost by class as
    a stacked chart; a limits row for a window with no reading; a line for a harness
    whose folder was never there.
  - The `limits` and `cost` blocks on the home view are unchanged.
- Interface 2, which is interface 1 plus four things. usage still offers interface 1.
  - `report` takes `folder`, a folder's whole path: it keeps the files whose `cwd` it
    is, whatever project key they carry. A path that is not absolute is refused.
  - `report("projects", by="folder")` groups by `cwd` alone.
  - A `terms` report's total carries `saving`, what caching saved over the report:
    `{input_tokens, read_tokens, reads_at_input, reads_cost, write_extra, saved}`. It is
    an estimate, the same tokens with no cache at the same prices. It is None when the
    report holds no cache read, and when a price group that holds cache reads or writes
    is unpriced or lacks a price the sums need. `moxi usage terms --json` prints it.
  - A limits row carries `opened`, when its window started, or None when the readings
    cannot say. `moxi usage limits --json` prints it.
- The page server's reads changed.
  - New `GET /api/window?harness=&limit_id=&minutes=`: one fresh plan window, with when
    it opened, the first and last reading of its period, and the sessions of that
    harness with requests since it opened (how many, their requests and cost since then,
    and the ten dearest). It writes nothing and makes no pull.
  - New `GET /api/restart-point?model=`: `{model, tokens, reason}`, the context size past
    which carrying on with a main session of that model costs more than restarting it,
    from the restart-point measure; `tokens` is null with the reason when there is no
    measure, no row for the model, or a price the model table lacks. It writes nothing.
  - `/api/limits` makes no Codex pull and so no longer waits on turns; its `pull` is
    always null. The stream's poller still pulls, and the `limits` topic carries what
    the pull did. A row carries `opened`.
  - `/api/sessions` takes `skip` and answers with `skip` and `count` beside `top` and
    `more`. `top` is at most 200 (it was 1,000). Sessions come dearest first, then by
    tokens, harness and session id. Each row carries `context`, the whole prompt of the
    newest request of the session's main file and the window it ran against, or null.
    A row no longer carries `title`.
  - `/api/session` carries the session's `context`.
  - An answer that names a session carries what names it: `{harness, session_id, name,
    folder, started, known}`. It is on each `/api/sessions` row, as `ref` on
    `/api/session`, and on `/api/window`'s last reading (`session`) and each session
    listed there. `name` is the name typed for the session in its harness, from the
    sessions module, null when there is none; a title the harness made up is not a
    name. `known` is true when the session's record was found, false when it is gone,
    and null when it was not looked for. For a session whose record is gone, `folder`
    is the index's `cwd` and `started` its earliest request in the index. The sessions
    module is asked once per answer.
- usage requires `moxi-sessions` 0.2.8 or later, for sessions' interface 5.
  - `/api/projects` takes `by=project|folder` and answers with `by` and `home`, the
    account's home folder.
  - Every report route takes `folder`.
  - `/api/terms` carries `saving` on its total.
  - Every report's answer, `/api/status`, `/api/window`, and `/api/limits` with its
    topic carry `today`, the page server's local date. The `limits` topic is published
    once more a day, when that date changes.

## 0.2.0 (2026-11-08)

- Config keys `index.wait_seconds`, `limits.codex_pull_after` and `ceiling.on` are now
  `index.wait_s`, `limits.codex_pull_after_s` and `ceiling.enabled`. An old key, set in
  the config file, is refused, naming the new one.
- The limits row field `age_seconds` is now `age_s`.
- Public names renamed for the naming rules (callers passing the old keyword or reading
  the old name must change): `moxi_usage.api.Row`: `age_seconds` is now `age_s`.

The first public release.

- usage needs moxi 0.1.6 or later.
- LiteLLM's license notice ships with the model table derived from its price file, as
  `data/LICENSE-litellm`, in the wheel and the source distribution, and the README's
  License section names it.
- The README says how to install usage, what it needs, and where its files live. The
  source distribution includes this changelog. The package declares keywords and
  classifiers.
- `moxi usage terms` and the `terms` report print every term of a cost: each price
  group's tokens, price and dollars for input, cache read, the two cache writes and
  output, adding up to the cost. Grouped by model it is a reconciliation table; by day,
  month or a session's agents it gives cost by token class and by price tier.
- `moxi usage requests` and the `requests` report give one row per request of a session
  or one of its agents: tokens by class, cost, context against the model's window, turn
  and compaction marks.
- The page gains a Cost terms view (the Reconcile table and the rates of the models in
  use, with a search over the whole model table), a cost-by-class measure on the daily
  view, and a session view with a per-request chart and a context curve.
- The token index moves to version 2 and keeps compaction markers and the window a
  harness reports. The first pass after the upgrade (`moxi usage index`, any report verb
  without `--no-pass`, `api.report(fresh=True)` or the restart-point measure) is a
  rebuild and takes about as long as `--rebuild`. The page asks you to run
  `moxi usage index` until one has run. usage 0.1.0 can't open a version 2 index; to go
  back, remove the index and let 0.1.0 build its own.
- Pressed buttons and the current view use the theme's selected colours, and chart
  series take its six series colours.
- The `ui` extra needs moxi-ui 0.2.3 or later, which has those colours.
