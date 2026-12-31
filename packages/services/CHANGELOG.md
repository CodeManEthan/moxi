# Changelog

## Unreleased

- A removal refuses a service added again under its name before its mark, with nothing
  marked and no listener called. A removal stopped after it began taking the unit away
  leaves the service out of every later install and upgrade, so its unit is not written
  again or started; `moxi services remove` again finishes.
- A removal listener now runs in a child process of its own, with 60 seconds for its
  import and its call, and is ended with everything it started at the limit and when
  services ends; while something of a call still runs the service stays marked. A
  second removal of a service while one runs is refused, and a removal acts only on the
  service it marked. A marked service's unit stays in place until its listeners have
  all said yes, so a refusal leaves it as it was, running or not. A list of listeners
  that can't be read whole, and a `SystemExit` at a listener's import, refuse the
  removal. `moxi uninstall services` calls no listener: while a module with one is
  installed it refuses as long as any of your services remains, adopted ones too, and
  names the removes. A start, stop, restart, disable or note that read a service before
  its removal was marked is refused. `service()` gives a `created` to the microsecond,
  later than any given before, an adopted Linux timer's key as `is_on`, and every folder
  of an adopted definition; a store not set up yet raises `Unreadable`.
- Another module can read one of your services by name through `moxi_services.api`
  (interface 1), `service(name)`, which gives none while its removal has started, and
  can be called before one goes, by a removal listener in the new extension group
  `moxi.services.removals`. A removal now marks the service, calls each listener with no
  lock held, then takes the unit and the service away; a listener that refuses, or can't
  be loaded, leaves the service as it was, and `moxi services remove` again finishes a
  removal that was stopped. An adopted service is now marked before it is forgotten too.
- The Services page opened at a row's address no longer scrolls to that row once the
  person has pressed, typed or scrolled, a press still under way included, so a late
  rows read no longer moves the page under a press. With no act of theirs it scrolls to
  the row as before; a new address starts over.
- A daemon's stop reads the daemon again for up to 5 seconds while it still reads
  running, so a stop on macOS, which launchd answers while the process is closing, no
  longer exits 1 with `not stopped` though it worked.
- The background-shell reminder's mark has a shorter name, so on Windows a deep state
  folder no longer puts its path past 260 characters, where the mark could not be
  written and the reminder came at every background shell.
- The doctor's project sentence now matches how many rows name the missing project:
  one row is one, and more are some.
- The doctor now says what is wrong with each failing or warning Services row in one
  plain sentence, and gives the remedy in words with a command to copy where one command
  runs on its own. Services has its short line on the Modules page, and its alert timer
  and approval watch have a name and a purpose a person reads.
- `moxi services enable MODULE/TIMER` of a module's timer with no switch, while its unit
  is not written as declared, writes that unit: at once for the operator at their own
  terminal, and for any other run on the operator's approval of that one timer, asked
  for and given as a turn-on's is. The approval is used by one write. A timer whose
  unit is as declared is refused as before.
- Services' page announces `phone_needs`, an empty list: it says the page is one a paired
  phone reads, and that its phone screen is made of no module but services. A browser UI
  shell that doesn't read the field shows the page as before.
- The background-shell reminder now says it is not carried into a Claude Code cloud
  session, so a cloud setup script no longer installs services for it alone. Under a
  turns without that option the other three guards load and the reminder is absent.
- A refused Claude Code background shell leaves the registration reminder for the next
  background shell that runs.
- When Claude Code starts a shell call in the background, Moxi reminds the agent to
  register the program as a service if it should outlive the session. The reminder
  appears once per session and can appear again after a clear or compaction.
- At the desk, a service whose runs launch sessions names the last session started
  and, when each of this week's launches has a known cost, what those sessions cost
  this week. An opened run names the session it launched. Both show only with the
  module that supplies them installed, and the phone shows neither. An opened row's
  labels, including `On schedule`, stay on one line.
- Services shows an adopted timer's schedule in the adopt panel and the opened row.
  At the desk, module rows show their declared titles, purposes and what needs them
  when those words are available.
- Services shows five recent log lines in an opened row and follows the last 200 on a
  full log page at the desk. Log text is redacted when secrets is installed.
- An active timer with unknown enablement shows its known future run in the Services
  list, alongside `can't tell`, while the timer is on and its last run did not fail.
- The Services page says since when a down daemon is down and the code its last process
  exited with (`down since 18:31`, `It exited with code 1 and is not running.`), and when
  an armed timer runs next (`last ran 19:00 · next 20:00`); a timer whose last run failed
  says when it runs again when opened. Each shows only where the supervisor says it, read
  in the same status call as before, and the down rows rise oldest first. `/api/rows` and
  `/api/row` give each row `ended`, `exit` and `next_run`, null when not known.
- The warning before a Stop or Restart of slots' server names each session at the desk
  from launcher's running launches, with launcher installed: the one launch running in
  the session's slot gives its name, and with turns installed too, turns' sessions say
  whether it is working now or when it was last active. The warning includes busy
  subagents whenever launcher reports them, including after the parent turn closes.
  Both are read beside `/api/ends`, with up to 1.5 s for reads that can add facts to the
  warning. Slots supplies the consent count. The phone reads neither.
- `/api/row` gives `switch_label`, the `label` the row's switch's setting carries (null
  without one, and on the phone, `redact`), and an opened Moxi row's `Switch` line leads
  with it, the key dim after it.
- Put it back marks only whole lines or settings in the approved block, and its answer
  shows the loaded settings that remain when outside files are left in place. The watch
  groups changed file lines outside the loaded definition into one notice per pass and
  reads systemd's octal escapes and escaped backticks in environment values.
- A module daemon that reads changed since approved can be put back whole as Moxi wrote
  it: `acts.put_back`, and `POST /api/put-back` (or `put_back` on `/api/act`) from a
  page with the person mark, at the digest the page drew. The whole of each file is
  copied first, nothing is approved and no message goes out; the row's waiting request
  and what was told of a version it no longer is go, so the same change made again is
  told again. `/api/row` gives each line that goes as `put_back`. A press cut off before
  its write is told once by the next watch pass.
- An install's change no longer carries an approval on when that approval held a change
  of the operator's own: the row reads changed since approved, and the operator is told
  once, with a request.
- A module daemon's other changes now include the lines of its files that the program
  and environment reads don't cover (a limit, a socket's line, a task's XML), read by the
  core's `moxi.units.differs`; recorded environment lines and plist values are read by
  the core's `read_env_line` and `plist_json`, so a value with a newline, a tab or an
  escape no longer reads as a change.
- A module daemon whose approval stands but whose files the core couldn't read reads
  `not known` (`approvals.NOT_KNOWN`) in place of approved; the watch tells nothing of
  it. The message of a change the page can put back names Put it back in place of
  undoing it by hand.
- `/api/row` gives `restarted`: how a launchd daemon's last detached restart went in
  this login. One that didn't load the plist again reads "The restart didn't bring it
  back:" on the row, and the watch tells it once, in one message for every such daemon.
- An approval the operator gives with `approve` (on the page or at the terminal) with no
  request waiting keeps the block it approved, as every other way of approving does, so
  Put it back marks a line that block held "you approved this".
- The Services page moves onto the shared UI kit: the 1200 px frame with a `Services`
  header, summary line and `Add a service` button; four summary tiles (`Running`,
  `On schedule`, `Off`, `Down`) with marks and no state colour on the tiles themselves; a
  toolbar with a find field (`/` shortcut) and an `All` / `Daemons` / `Timers` segmented
  control alongside the project filter; one boxed table with aligned columns, plain status
  marks, heading rows per group, problem lines on rows in trouble, and a chevron button
  opening each row in place (dropping lower-priority columns under 960 px and stacking
  into labelled cards at 720 px and under); and the kit's empty state and failure notices.

## 0.1.4 (2026-12-24)

- The store moves to schema version 10, which adds requests, approvals, declines and the
  messages owed to the operator. `moxi install services` migrates it, and an older services
  refuses it.
- A daemon that a Moxi module ships and the operator approved is no longer left alone
  when it changes. When its unit starts another program than the one Moxi wrote, the
  approval watch puts Moxi's back, copying each whole file first into services' state,
  and tells the operator in one message that names the copies and says, by the files
  put back, whether other edits in them went too. The running process is not stopped.
  Another change (on systemd the environment wherever it is set, the working directory
  or another command; on launchd another plist key) stays, reads changed since approved,
  and is told once, in the put-back's own message when there is one. A change approved
  as it stood that goes again is told as a version not approved; a change `moxi install`
  wrote keeps the approval and is told, unless it adds a daemon under the approved
  switch: then the approval stays as it was given, the row reads changed since approved,
  both daemons run, and the operator is told once that approving covers both.
- Inside services, `acts.adopted_kind`, `store.Ledger.last_asked`, `store.marks_of` and
  `told.about_json`, which nothing used, are gone, and so are two steps for a core older
  than the 0.1.14 services needs. What services does is unchanged.
- `moxi services stop slots/server` and `restart slots/server` ask first. They read what
  is in use in slots' server's slots as the page does; with nothing in use they go
  ahead, and otherwise, or when the slots can't be read, they say how many sessions,
  open slots and jobs would end and ask `[y/N]` at the operator's own terminal, asking
  again after a yes when more is in use than was shown. Any other run is refused (exit 3)
  with nothing stopped, and `--force` acts without asking. With several ids the question
  or the refusal comes before any is acted on.
- The alert pass no longer clears, or tells again, a failure only because it could not
  read where the row comes from: a pass whose doctor child failed or ran past its bound,
  whose supervisor read gave no unit a state, or whose store can't be read leaves each
  row of that source as it was. `alerts.json` keeps each episode's sources; a record
  without them reads as before.
- `moxi services pause ID... [--for 1h | --keep "WHY"]` and `resume ID... [--kept]`
  hold a timer's runs through its pause record, which the gate reads, and end the hold;
  nothing is turned off. An agent may pause an approved timer, a module's timer with no
  switch and one that is off; one on and never approved, or changed since, is refused.
  Each caller, by comms name or session id, has its own entries; a `resume` that ends
  nothing of the caller's while another's pause stands exits 3. An agent's pause that ran
  out, and its kept pause, are told to the operator. A paused timer reads `paused` in
  `list`, `show`, the doctor and the page, `start` and `restart` of it are refused, and
  `moxi uninstall services` ends every pause.
- services' guards name the settings each of them reads, in `SETTING_KEYS` beside
  `GUARDS`: each guard's switch, and no other setting.
- The services page approves. A page opened from the operator's own terminal carries
  ui's person mark (ui at interface 4): there, `Approve` and `Decline` act on the block
  the page showed, by the request's id and digest, and nothing is approved when either
  moved; `Enable` and an add with enable record the operator's approval, way `page`.
  Without the mark, Approve and Decline are refused, `Enable` takes the request path as an
  agent's turn-on does, `Disable` pauses, and removing an approved row tells the operator.
  Every row carries its approval state; `/api/row` gives the block whole, unmarked, only
  to a request with the mark, so a paired phone with the mark shows that whole command
  line. Page acts run the watch's before and after steps as the CLI does. The texts that
  list the ways to approve name the services page where ui offers the mark.
- The schedule guard refuses `moxi launcher answer` handed on by another program
  (`script -c`, `ssh`, `setsid`, `sudo`, `systemd-run`, `tmux`, `screen` and the like),
  `--said` or not, as it refuses `moxi services approve`. An approval aim typed into a
  terminal is refused with or without a request's code, by `xdotool`, `wtype`, `wezterm`
  and `kitty`'s `send-text`, PowerShell's `SendKeys` and osascript's `keystroke` as by
  `tmux send-keys`, and so is one with quotes inside its words or a line continuation
  between them. An agent's own `moxi launcher answer ID yes --said WORDS` runs as before.
- The schedule guard's pre-filter reads a long command in a time that grows with its
  length: a word such as `systemctl` or `brew` said many times over no longer makes it
  read to the end from each one.
- With the launcher at interface 14, an agent's turn-on that finds the ask open asks the
  launcher again under the same id, so that a yes typed to that agent counts; its refusal
  says nobody can tell it of the answer unless it is the agent the launcher tells.
- The approval watch's message is the ask: with the launcher at interface 14 and a comms
  that keeps replies to it, the launcher sends it with no agent behind it, and a plain yes
  to it does at the next pass what it asked, for the version it showed: turn a changed
  timer on, start a held daemon's new version, or approve a running row as it is. A row
  changed since stays off and gets a new message; a no is a decline. Joined messages, an
  agent's ask there first and a launcher or comms without it keep the mail with the code.
  A run inside an agent's session no longer sends what is owed, nor counts a try for it.
- A plain yes approves a timer or a daemon. With the launcher installed (the new
  `launcher` extra), an agent's refused turn-on also asks the operator through the
  launcher, and the request keeps that ask's id beside its code; `moxi services enable ID
  --request RID` reads its answer and asks nothing. The request, its code and
  `--approved` stay as they were, and work beside it. A "no" there is a decline. The
  operator's own act on the row, their `disable` included, ends the request and the ask
  alike. `show` and `list --json` give the ask's id.
- A press on a button or a link of the Services page counts though the page moves it while
  the press is down. An opened row draws its log, unit and acts a moment after it opens,
  and every row under it moves down; a press on another row's `Open` just then did
  nothing.
- A typed yes approves. A new turns guard, `services.prompt-approval` (switch
  `prompt_approval.enabled`, off by default), records the approval of a waiting timer or
  daemon when a prompt typed to the asking Claude session, at its terminal or through
  Remote Control, says `approve` and the request's code; the agent's next `moxi services
  enable` then goes through. The refusal names this way only where it works.
  Another program can type that yes into an agent's session, and Moxi can't tell.
- The operator is told. An approved timer that changes is turned off and its approval
  ends: at once when a `moxi services` command finds the change, else at the next pass
  of the approval watch (`services/approvals`, every 15 minutes, a new console script
  `moxi-services-approvals`), which exists while something is approved or owed. A changed
  adopted daemon keeps running and its new definition is held back until approved; a
  module's own daemon is left as it is. Each such end, an off made outside Moxi, a removal
  by another run, and what runs without approval are recorded as a message in the same
  transaction, then mailed through comms' teller and rung into the operator's chat until
  heard; `moxi install services` records one message for everything running without
  approval. `moxi services note ID --approval PTR` keeps a pointer to a yes, approving
  nothing. A yes typed at `moxi install` for the exact unit written counts as an approval.
  The schedule guard refuses raw stops of the watch, and `moxi doctor services` fails
  while a message is unheard or the watch is off.
- A comms message of the operator's own approves only when it carries comms' person mark,
  and the refusal names that way (`in a comms message of their own that says "approve
  CODE"`) only when the running comms daemon keeps the mark (comms interface 11). An
  older comms gives no mark, so its messages from the operator's lane approve nothing.
- The schedule guard, `services.schedule` and `services.schedule-scripts`, two guards for
  turns (the new `turns` extra), on while `schedule_guard.enabled` is true (it ships
  off): an agent's shell command that turns on a timer, a scheduled job or a login
  service, itself or in a script file it runs, is refused and sent to the `moxi
  services` command that registers it, or to the operator where services can't hold it;
  so is a shell call that would answer an approval request. A call that names such a
  command and can't be checked is refused; a script that can't be read runs. `moxi doctor
  services` shows it in a `schedule guard` row.
- Turning a timer or a daemon on needs the operator's approval of exactly what it runs
  and when, unless the operator runs the command at their own terminal
  (`moxi.terminal.person()`). Daemons need an approval now too. Any other run's
  `enable` or `add --enable` records a request, prints the block with a two-word code
  and the ways to approve that work here, and exits 3; once approved, the same command
  goes through. The person's own turn-on records an approval.
- New verbs: `moxi services approve ID` and `decline ID`, at the operator's own terminal
  only, each after a typed answer; `revoke ID` ends an approval or a waiting request.
  `enable ID --approved comms:<id>` reads a comms message (interface 8) from the
  connector's identity, or from the operator with comms' person mark, as the approval.
- An approval ends when the row changes, the operator turns it off, it is turned off
  outside `moxi services`, or on revoke, decline or remove; another run's `disable` of a
  row that is on is a pause, which lasts only while the row stays off. The alert pass
  records a turn-on or an off made outside `moxi services`. `show` and `list --json` give each timer's and daemon's approval state, and
  `moxi doctor services` warns of rows running without approval and rows changed since
  approved. Every row that is on when you upgrade reads as running without approval until
  you approve it.
- `moxi doctor services` warns once for each armed timer this account owns that no
  services row or Moxi unit holds. Each row names the timer and gives a
  `moxi services add NAME --unit REF --timer --enable` command that keeps it running
  while it is registered. When the armed timers can't all be read, one `timer inventory`
  warning says why.
- A migration the core refuses is shown with that refusal's own words, and exit 3, by
  `moxi services`, by `moxi install services` and by the page. A store a newer services
  wrote still says to upgrade it with `moxi install services`.
- An open row keeps its place while its state changes, then rises when it is closed.

## 0.1.3 (2026-12-18)

- `moxi services add NAME --unit REF.service --triggered` adopts a systemd service that
  runs when another unit's run ends. The row is stored on, and the add takes no
  `--health` or `--launches-session`. `enable` and `disable` are refused; `start` runs
  it once and `stop` stops a run. While it waits, its verdict is
  `ok` with cause `idle`. A failed run is `warn` with cause `last-run`, which the alerts
  pass tells and then clears once the unit is inactive again. The store's schema step 4
  makes the services table again so its kind check includes `triggered`; every row is
  kept. An older services refuses a store at step 4 as too new.

- services' own `alerts` timer is a module row, `services/alerts`: `list`, `show`, the
  page and the alerts pass read it, `enable` and `disable` set `alerts.enabled`, and the
  pass counts its silence. A crashed pass is still told once, as `alerts pass`, and not
  again as the row's last run. `add` refuses the name `alerts` (exit 3) before storing
  anything. A row stored under it by an older add is hidden from every verb and read but
  `remove`, which removes it and leaves the timer's unit and switch alone; the doctor
  warns of it with that fix.

- An act's and a read's wait for the core lock (an act's 30 s, the page's and a
  row read's `ROWS_WAIT_S`) lasts its whole time before it says the lock stayed held.
  On Windows a timed lock wait ends on the system's clock tick and could give up as
  much as a tick (about 15.6 ms) early; a wait that ends before its deadline now waits
  again for the time left.

- `moxi services add NAME --unit REF --timer` takes `--every`, or `--at` with `--days`:
  the schedule the adopted unit already runs on, recorded on the row and never written
  into the unit. `list`, `show` and the page print it, and the alerts pass counts an
  adopted timer the gate wraps for silence by it; one adopted without a schedule is left
  out of the count as before. An adopted daemon still takes no schedule. The store's
  schema step 3 makes the services table again so its check lets an adopted timer hold a
  schedule; every row is kept. An older services refuses a store at step 3 as too new.

- An alert timer, `alerts`, behind `alerts.enabled` (off by default), with its console
  script `moxi-services-alerts` and the verb `moxi services alerts [--dry-run] [--json]`.
  Every 15 minutes it runs `moxi doctor --json` as a child, bounded at 300 s, and reads
  services' verdicts; a row failing in two passes in a row is told once to comms' queue
  owner under services' send-only name `services`, reminded daily and said once when it
  clears, at most one message a pass. A timer with no run for three of its periods of
  awake time, and at least an hour, gets a doctor record. An alert the owner doesn't read is copied to comms'
  connector identity with one ring of the operator's chat; each alert key's reader is
  kept in the new store `alerts.json`. The doctor's new `alerts` row is `off` while the
  switch is, warns without comms or a queue owner or after a ring of the last day
  answered `off` or `failed`, and counts the last day's alerts by reader. comms is a new
  optional link (the `comms` extra, moxi-comms 0.3.2 or later).

- A Moxi row whose unit is missing names `moxi install <module> --units-only` as its fix
  when the core has that flag (`moxi.units.write_fix`), and `moxi install <module>` with
  an older core. `moxi services enable` of a module's timer whose unit is not written
  yet says so in one more line naming that command (with a core that has
  `moxi.units.unwritten_timers`). services' moxi requirement is unchanged.

- Every time services shows follows the core's time zone and clock settings: `list`'s
  "since" and last run, `show`'s runs, stop and "added" lines, the verdicts' "stopped by
  hand at" and "last run failed (... at ...)", `watch`'s lines, and the page's times,
  which ui's shared formatter writes. A schedule's times show in the clock setting, with
  "machine time" after them when the zone setting names another zone than the
  machine's; `--at`, the add panel and `/api/add`'s `at` take a time in either clock
  (`5:30 PM`, `17:30`).
  The page's runs today are counted by the day in the shown zone, and `/api/rows` says
  `in_machine_zone`. services now requires moxi 0.1.13 or later; the page needs moxi-ui
  0.2.9.

- The doctor's `project:<key>` rows, `off` while projects is not installed, now say so
  in a field of their own: `moxi doctor --json` writes `"needs": "projects"` on them.
  With a projects that is installed but won't load they carry none. Their words are
  unchanged. services needs moxi 0.1.10 or later.

- The package metadata names Linux, macOS and Windows as the systems CI covers.
- The page needs moxi-ui 0.2.9, the first to define the kit's switch that the add
  panel's choices are drawn with, so the `ui` extra asks for moxi-ui 0.2.9 or later.
- The add panel's choices of two or three (how it runs, what it is, the schedule, on or
  off) are moxi-ui's `<moxi-ui-switch>`: the chosen one is outlined in the accent, and the
  arrow keys step the choice. Needs the moxi-ui that defines it.
- `moxi services enable` of a timer (a module's or yours) and a `moxi services add
  --enable` that makes a timer (`--timer`, or an adopted systemd `.timer`, which is a
  timer without the flag) refuse with exit 3, writing nothing, when an agent's session
  started the run (the core's `moxi.terminal.agent()`). Needs `moxi>=0.1.11`, which
  services now requires. Disabling a timer, and every act on a daemon,
  goes through, and so does the services page's enable, which runs in the ui daemon.
- The add panel reads the typed unit through moxi-ui's `readLater`, so the page root's
  `data-reading` mark counts that read from the keystroke until what it fills in is
  drawn, and a test's press waits for it. A user sees no change. The `ui` extra asks for
  moxi-ui 0.2.8 or later.
- An opened row draws its foot (its acts) and its module's links only once the row's own
  reads (`/api/row`, and `/api/ends` for slots' server) have answered, so a line those
  answers add, such as `Unit` or `Needs it`, no longer moves `Stop` under a press.
- `moxi_services.jobs.Jobs.close` now waits for the jobs thread to end, after the jobs
  queued before it have run, and raises `TimeoutError` when a job still runs after
  `wait_s` (`CLOSE_WAIT_S`, 10 s, by default). A test that closes the table in its
  teardown no longer lets a job it started run on into the next test. The page server
  never closes its table, so the page doesn't change.
- The page's `Reading…` line, while its first read is out, shows once that read has
  been out 400 ms in every browser. In Firefox it could stay blank until something
  else redrew the page, since the page checked the wait against `Date.now()`, which
  Firefox coarsens. It now takes the wait from moxi-ui's `WaitClock`, so the `ui` extra
  asks for moxi-ui 0.2.6 or later.
- The page is rebuilt around what needs you: the rows that need you rise into a first
  group, worst first, the rest are grouped by project and Moxi's by module, each row
  says in words what it is doing, and an opened row shows its lines and the acts of its
  foot. Acts go at a press and are followed to their end, asking in place only where
  they spend usage, remove a row or end slots' sessions; adding and adopting move into a
  panel; the page has addresses for a row, a project, and the panel. With the gateway's
  acts on, the phone offers every row act but Remove through the shell's sheet.
- A verdict gains `cause` in `moxi services list --json`, `show --json`, `watch --json`
  and the page's reads: one word for each case a verdict tells apart, listed in the
  README's "One verdict per row".
- The page's rows gain a timer's declared schedule (`timing`), `ends_slots` on slots'
  server, `has_settings` on a module row whose module has settings, the last run's
  `exit` code, when its health check ran (`checked.at`), a failing timer's
  `streak` and `wrapped` on an adopted Linux timer; the list gains `at`, when the supervisor was read, and the stream sends it
  again at least once a minute. One row's read gains the unit that runs it, every id
  the supervisor knows it by, and a timer's runs today; a new desk read says what the
  supervisor knows of a unit not yet adopted. A module row in `moxi
  services show --json` gains a timer's `every`, `at` and `days`.
- With the `ui` extra, a `project-facts` component reports each project's failed and
  warned services to the Projects page, and the opened project's `Services` row.
- The `adopted` switch table carries page fields, which `moxi config services show
  --json` prints and the settings page draws: a plain label and a line. services needs
  moxi 0.1.9 or later.

## 0.1.2 (2026-11-08)

- `moxi services watch --every` is now `--every-s`, with no alias.
- The process fields `uptime_seconds` and `cpu_seconds` are now `uptime_s` and `cpu_s`.

The first public release.

- One list of every daemon and timer on the machine: each installed module's, commands
  you add, and units already on the system that you adopt, each with one verdict, and
  `moxi services list`, `show`, `add`, `remove`, `start`, `stop`, `restart`, `enable`,
  `disable` and `watch`.
- With the `ui` extra, a page in the browser UI shell and a block on its home; with the
  `projects` extra, rows filed under projects.
- services needs moxi 0.1.6 or later.
- The package metadata gains the README as its long description, keywords and
  classifiers, and the source distribution includes this file.
- The README gains install, dependency and license sections and a line on what Moxi is.
