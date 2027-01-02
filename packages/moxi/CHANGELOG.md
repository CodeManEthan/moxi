# Changelog

## Unreleased

- On Windows an act on a unit is no longer told as failed when it reads Moxi's record of
  the units it wrote while another process replaces that file: the read is tried again
  for a moment. A record that stays refused is still named as one that can't be read.
- On Windows, reading scheduled task status loads the required PowerShell modules
  directly. This avoids timeouts caused by searching every installed module on the
  first read.

## 0.1.17 (2026-12-30)

- On Windows `moxi install` and `moxi uninstall` change nothing while a session or another
  program of Moxi's is still open: they name it, say to close it and run the same command
  again, and exit 3. Before, uv stopped halfway and removed Moxi's whole environment, and
  no `moxi` command started any more. Moxi's own daemons don't count, and an install that
  changes no package goes on. `uv tool upgrade moxi` is uv's own command and doesn't look:
  close the open sessions first.
- `moxi install`, its extras and `moxi uninstall` no longer take a module that stays
  installed to an older version, or to the empty 0.0.0 that holds its name on PyPI. Where
  no released version of an extra fits beside what is installed, nothing changes, the exit
  is 1 and one sentence names what can't be had. With comms installed,
  `moxi install comms --with cache`, `--with memory`, `--all`, `moxi install cache` and
  `moxi install memory` end so until those releases are out. The tool's uv receipt keeps
  the version of each installed module as the least that `uv tool upgrade moxi` may leave,
  so an upgrade raises them and never replaces one that doesn't take the new core yet. A
  source given with `--from` may still be older.
- `moxi install comms` and `moxi install statusline` install both from PyPI by name. The
  shipped catalogue, now version 17, no longer marks them unreleased.
- On Windows a detached console program gets its own console without a window.
  This keeps the Python interpreter started by a command's script launcher from
  opening a console window during background work. `moxi.proc.run` with
  `end_leftovers` returns on Windows only once what it ended is gone.
- On macOS a second install whose unit changed no longer leaves the service stopped:
  each step that boots a job out (a changed unit, a removed one, `stop`, `disable`)
  waits until launchd has ended it, at most 5 s, before a bootstrap, so a bootstrap no
  longer fails with `5: Input/output error`. At that bound the step fails and says so.
  A start right after a stop loads the job. A bootstrap refused while launchd still
  lists the job reads the job's own state: one that runs, has stopped or waits for its
  restart is "already loaded" at once; one launchd is ending (`SIGTERMed`) is waited for
  and loaded once it has gone. Still there after 5 s, or in a state Moxi can't read, the
  start fails, quotes the state and names the commands that look again and start it.
- On macOS `moxi install <module>`, `--units-only` and `--setup-only` load a unit whose
  plist is current but which launchd has not loaded, and say so; before, they said the
  units were current and left it down. A unit declared `enabled = false`, switched off,
  or disabled stays down. `moxi doctor` names `moxi install <module> --units-only` as
  the fix for such a unit (`inactive (not loaded)`), in place of its log's path.
- `moxi.terminal.walk_moxi()` looks for Moxi programs, units and start marks through
  agent harnesses. It distinguishes a blocked harness view from a clear climb.
- With services installed, the line `moxi install <module> --units-only` prints for a
  timer with no switch that it leaves unwritten names `moxi services enable
  <module>/<timer>`, which asks the operator's approval and then writes it, beside the
  operator's own run. services 0.1.4 still refuses such a timer; a later one writes it.
- `moxi doctor moxi` has a `disk` line: the room left on the disk of your home folder,
  or on the disk with the least room where Moxi's data, state, cache or config folder is
  on another. The new setting `disk.min_free_gib` ships as 0, which sets no limit; once
  you set it, the line fails while less than that many GiB are free. On the Settings
  page it is "Disk kept free", in a section Disk.
- Module announcements can set `START_LINE` to a fixed line for agents or to `row` when
  the package's turns listener supplies it. `moxi modules --json` includes `start_line`
  for each module, empty when omitted.
- The module catalogue lists Tracker as unreleased.
- `moxi.proc.memory_kills(scope_path, since)` lists the processes the kernel ended for
  memory in one scope since a time, read from the system's log on Linux: each with its
  pid, name, time and whether the scope's own limit, another group's or the whole
  machine did it. With `unit=` it says whether systemd-oomd ended the unit. Its answer
  says when the log could not be read or starts later than the time asked for, and on
  macOS and Windows that there is no such log. `moxi.proc.suggested_cap()` gives the
  memory limit to suggest for one agent session on this machine (a sixth of its memory,
  at least 4096 MiB, in steps of 512 MiB, and half of that for swap), or says that none
  can be made here. No setting changes.
- Doctor explains memory cap, memory gate and registered Python environment problems
  in plain language, with commands shown separately where they can run on their own.
  New records of failed service or socket restarts carry their own explanation.
- The terminal record includes Grok's two switches for reading Claude's files.
- The install list describes the result of the last question about a module's own
  items. An unanswered question or a failed setup no longer leaves an earlier yes
  saying that your settings changed.

- `moxi.terminal.desktop_keyring_locked` reads the default Linux Secret Service
  collection's lock state with a deadline and without starting an unlock prompt.
- On macOS a run in launchd's own session whose starter has ended is cut off. The first
  process of that session is launchd, so the process right under it decides: a pid
  `launchctl list` names was started by launchd and still records, and one it does not
  name was adopted and does not. A list that can't be read ends the walk unread, as a
  failed `launchctl list` already did. Linux, Windows and a container whose own first
  process leads the session are unchanged. A process view answers `started_by_launchd(pid)`
  for that question.
- `moxi install` no longer asks about a module's switches, its timers, its skills or its
  optional extras, and it comes out the same whoever runs it, you or an agent. A new
  install takes what Enter gave at each question: a switch its package marks to start on,
  such as turns' removal guard, goes on, every other switch and every new timer stays off,
  and no extra is added. Skills are placed
  only with `--skills`, extras with `--with` or `--all`. What you set or answered before
  stays, and an update changes no choice: a switch nobody ever answered keeps the value it
  has. A timer whose command or schedule changed still goes off, and the install says so.
  A module's own setup may still ask about something that was yours before Moxi.
- The questions that are left in `moxi install` reach you, and only you, when you type it
  at your own terminal: a setup's question about something of yours, whether to move a file
  of yours aside under `--replace`, and those of `--units-only`, which held every such timer
  and asked nobody. A script you run in your own terminal asks you too. In an install that
  an agent, a timer or a service runs, or a script with nobody at its terminal, nothing is
  asked and what is yours stays. `--replace` used to ask in an agent's terminal too.
- `moxi install --replace` and `moxi uninstall` ask their questions in a Git Bash window on
  Windows, where they took no for an answer without asking.
- `moxi install` ends with one list: what is on, what is your own, what is off and what
  isn't installed, with the command that changes each. An update prints only what is new
  or changed. What failed stands on top, with the command to run again. The list takes
  the place of the hints an install printed along the way.
- `moxi modules --choices`, new, shows that list at any time, `moxi modules --choices
  MODULE` one module's part of it, and `--json` gives it to a script.
- Running `moxi install` again after one that was cut off also finishes the setup of each
  required module and each installed extra that was left without one. It set up only the
  module you named. The command a stopped install prints now has every option you typed.
- `moxi config MODULE show --json`: a key's `install` has `settled`, true while the key
  stands as an install left it and nobody has chosen. `moxi config set` and `unset` of
  such a key now count as an answer, as `moxi config answer` does.
- `moxi.choices`, new, for a module's code: `ask_own` asks the person about something of
  their own during a setup, only at their terminal and only until the setup has finished
  once; `Choice` is one line of the list; `listed` reads every line. A module adds lines
  of its own with `CHOICES` in its announcement, which an older core ignores. `QUESTIONS`
  and `QUESTIONS_YES` keep their form: they now name the switches an install settles and
  those a new install turns on.
- Core doctor warnings and failures say what went wrong before showing their detail, with
  instructions and a separate command where the fix can be run on its own.
- An agent's run no longer writes the record of your terminal's environment by two ways
  that were open. `moxi.terminal.write`, the test kits' writer, refuses the account's
  real record (`PermissionError`), where a program with a cleared environment used to
  reach it; under `MOXI_ANCHOR_HOME`, or with another `path`, it writes as before. And
  the terminal walk gives a run whose starter has ended as `Undecided`, `N1` with the new
  `reason` `cut`, where it found nothing before: such a run doesn't record, says so in
  one line, and fails the person test (`moxi.terminal.person`). A process view handed to
  the walk needs a `session(pid)` method.
- `moxi.owned` reads the files each process has mapped from its `maps` on Linux, in place
  of the much slower `smaps`, and names the same files. `mount_table()`, new, reads the
  mount points once, and `tree_problem` and `mount_points` take them as `mounts=`, so a
  listing of thousands of folders reads the table once. `changed_since` walks a large
  tree in less time, with the same answer.
- `moxi.units` exports `run_unit` and `RUN_UNIT_ENV` for modules that read a unit's run.
- `moxi doctor` keeps the rows a module's check gave before its 10 seconds ran out. Before,
  one slow row at the end lost them all. The row that says the check did not finish still
  fails, and now says how many rows came and that the rest was not looked at.
- `moxi.run.run_unit(env)`, new: which unit's run a process is in, as `<module>/<name>`,
  or None. The gate gives its command `MOXI_RUN_UNIT` (`moxi.run.RUN_UNIT_ENV`), naming the
  unit and the gate's own process, which counts only while that gate runs. For a wrapped
  systemd timer, the lookup finds `INVOCATION_ID` in the asking process's Moxi home until
  `--result` clears the start stamp. No unit file changes.
- `moxi.paths.socket_path` and `moxi.ipc.address` take `make=False` to resolve a short
  Unix socket address without creating its directory or changing its permissions.
- `moxi.owned.Processes.using` looks a folder up in the sorted paths of the processes it
  read, in place of comparing it with each one, so asking about thousands of folders no
  longer takes a minute. Its answer is the same.
- Unit log reads track journal continuations by stream and join rolled files only
  after checking that the files still belong to the same roll. A systemd timer whose
  service cannot be identified returns a log problem.
- `moxi.units.log_lines(module, name, count=)`, new: the newest whole lines of a unit's
  log, oldest first, at most 400, as `LogLines`; a foreign unit's with `module` None. On
  systemd it reads the journal through a new read-only fence verb, each line with its
  time. On launchd and Windows it reads at most the last 256 KiB of the log file, on from
  its rolled `.1`, and only a regular file. A line the read began inside, a last line
  with no line end, and a journal entry that goes on from one cut at journald's line
  limit are left out; colour codes and control characters are taken out. On Windows the
  file is opened so that the gate may roll it meanwhile, and the gate's roll now waits
  up to a second for a read of its `.1` to end instead of dropping that output.
- Systemd timer schedules keep extra triggers and timing options in the native text.
  Task Scheduler omits the next run for disabled tasks and leaves fixed-offset calendars
  out of declaration fields. On Windows, a daemon's last end and exit require a run line
  that can be matched to the task's latest start. Systemd setup errors 246 and 247 give
  no program exit code.
- `moxi.units.status` gives three more facts, each None where the system doesn't say it.
  A daemon that is not running has `ended`, when it last stopped, and `exit`, what its
  last process exited with (128 + the signal for one a signal ended). `exit` is never a
  supervisor's own code: systemd's own codes from 200 up, launchd's 78 for a program it
  could not start, and Task Scheduler's own results all give None. A timer that will
  fire has `next_run`. On Windows, Moxi's daemon reads both from its newest run line only
  when that line is its last run's, so a gate that was killed gives neither.
- `moxi.units.schedule(ref)`, new: when a timer runs, as its supervisor holds it, with
  what is switched off left out, as a `TimerSchedule`. It gives `every`, `at` and `days`
  in a declaration's form only when the triggers that are on say exactly that; else, on
  systemd only, the manager's own words in `text`; else neither.
- On systemd, a unit's `since` is read from the wall time systemd kept, not worked out
  from the monotonic clock, so a unit that started before the machine slept no longer
  shows a start that is too late.
- A doctor row (`moxi.doctor.Row`) and a record (`moxi.doctor.record`) may carry, by
  keyword, `problem`, one plain sentence saying what is wrong, and their fix in parts:
  `fix_words`, and `fix_command`, given as a list of words and held as a line quoted for
  this system's shell. A fix in parts writes `fix` as `<words>. Run: <command>`, so every
  reader of `fix` gets the whole fix; a ready-made `fix` may have words above it, and
  `fix` with `fix_command` is refused. Only a `warn` or `fail` row keeps `problem`. A
  copy, a pickle, `_make` and `_replace` take the held line as it is, and `_make` takes
  nine values. A record's file entry adds each part that was given and keeps the whole
  `fix`; the doctor's row for it names the command that clears it. `moxi doctor --json`
  adds `problem`, `fix_words` and `fix_command` to a row that carries them, and the plain
  report prints a row's problem before its detail.
- An announcement may give `SHORT_SUMMARY`, a few words that read on from the module's
  name, and `SHOWN_ON`, for a module with no page, the modules whose pages show its work
  with the words read before each page's title; neither needs a raised `ANNOUNCES`, and
  `Found` carries both as `short_summary` and `shown_on`. An empty or multi-line
  `SHORT_SUMMARY`, or a `SHOWN_ON` that is no table of module names to one line each,
  makes the module broken with the reason. `moxi.modules.CORE_SHORT_SUMMARY` is the
  core's own line, which `moxi modules --json` gives as its top-level `short_summary`.
  A catalogue row may give `requires`, the modules it needs besides the core
  (`catalogue.Entry.requires`, None when the row doesn't say); `parse` refuses one that is
  no list of module names, names one twice or names its own module. The shipped
  catalogue gives every row's. Each row of `moxi modules --available --json` gains
  `brings`, what installing it would add beside it (`catalogue.Catalogue.brings`), null
  when that is unknown.
- Announcement schema 6 adds a `DAEMONS` or `TIMERS` entry's words for a person, each
  optional and one line: `title` (at most 40 characters), `purpose` (at most 160) and,
  for a daemon only, `needed_by` (at most 160). A module that gives one without
  announcing 6 is broken with the reason, and so is an empty, multi-line, too long or
  non-text value, or `needed_by` on a timer; a run-time declaration is held to the same
  rules. The unit's `Spec` in `moxi.units` carries them, None when not given. No unit
  file and no declaration digest holds them, so adding or changing one rewrites no unit
  and ends no approval. The README says how the announcement schema works.
  If a module announces 6, a core capped at schema 5 refuses the whole module.
- `moxi.proc.lower_priority`, new: a program that works in the background calls it to give
  way to what you are doing. It lowers its own process, and what that starts afterwards,
  to nice 10 on Linux and macOS and to the below-normal priority class on Windows. It
  never raises a priority that is already lower, and returns False where the system
  refuses.
- `moxi install MODULE --set KEY=VALUE`, new: sets one of the module's settings before its
  setup runs, checked as `moxi config set` checks it. `--set OTHER:KEY=VALUE` does the
  same for an extra or a required module the install sets up. A value that is refused
  stops that module's setup and the install exits 1. An install choice given this way
  counts as answered. A timer's switch isn't taken: the refusal names the `moxi config set`
  to run once the module is installed.
- The documentation for `moxi.store.connect_read_only` explains when SQLite can
  create WAL and SHM sidecars.
- `moxi.harnessfile.backup` names a backup from one reading of the clock, so a backup made
  as a second turns sorts after the ones before it and is not the one pruned.
- `moxi uninstall` keeps every module the uninstalled one pulled in, and names each that
  nothing else holds with its own uninstall line: in a uv tool environment it follows
  what the receipt asks for, with its extras, all the way down, so a module that only an
  extra nobody asked for would reach is written into the receipt instead of going
  without its teardown. A module that the receipt asks for by itself is not named.
  If an earlier `moxi uninstall` took turns away like that, its two plugins are still on
  in Claude Code: `moxi install turns`, then `moxi uninstall turns`, takes them out.
- On Windows, a Moxi program (a daemon, a helper in a Claude Code session, a command)
  could end by itself some seconds after something in it read the system's name, in an
  access violation: Python asked WMI on a thread it then left running. The core's import
  now has every such question answered without WMI in Moxi's own programs, whoever asks,
  a library included. A program of yours that imports the core is left as it was.
- `moxi.place.Item` takes `form="copy"`: that one item is copied, a folder or a file, on
  every system, whatever `skills.form` says. An item without it is placed as before.
- `moxi.harnesses.config_dir`, new: the folder a harness reads your own files from, such as
  skills, agents and rules. For OpenCode, Muse and Antigravity that is not the harness's
  own folder. Antigravity's own folder, `~/.gemini/antigravity-cli`, is in the harness
  table too, so `moxi.harnesses.own_dir` gives it. A test run that would write into your
  own Muse or Antigravity config folder is refused, as for the other harnesses.
- `moxi.modules.extensions` takes `module`, the name of one module: it then reads the
  group's entries from that module's own distribution and opens no other, as
  `moxi.modules.load` does. A command that wants one module's entry starts quicker with it.
  Without it, the group's entries come from every distribution, as before.
- `moxi.units.differs`, new: each part of a module's unit that is not as Moxi wrote it,
  its files, drop-ins of the person's on Linux, and a pending reload, and whether a
  restart still loads it again. `moxi.units.put_back` takes `whole=True` to copy and
  restore all of them, and its result names each copy beside the file it was taken of
  (`PutBack.copied`). On Windows a task, and each of its triggers, that is off stays off
  when it is put back, with or without `whole`. On Linux a drop-in folder a put-back
  leaves empty goes with the drop-in. On macOS a restart after a put-back of a changed program starts
  Moxi's program: the restart loads the plist again instead of restarting the job
  launchd still holds. `moxi.units.read_env_line` and `moxi.units.plist_json` read back
  a systemd `Environment=` line and a plist value as values.
- `moxi.config.switch_problem` is the switch check `moxi.units` has offered, which stays
  there too; it loads none of `moxi.units`. `moxi.modules.extensions` reads the metadata of
  the distributions with an entry in the group only.
- On macOS `moxi.proc.run` with `end_leftovers=True` returns only once what it ended is off
  the process list. It could return some milliseconds early, since macOS stops giving a
  killed process's group before it stops listing the process.

## 0.1.16 (2026-12-24)

- `moxi.place.apply` takes `on_moved`, a function told of each path of the user's that a step
  moved aside and that has not gone back whole, with the step and the copy's path. A
  refusal of `moxi.harnessfile` says why as a word (`Refused.cause`: `unread`, `not-json`
  or `not-object`), and its `write` takes `changed_line`, the line to return for a file that
  changed since it was read. So a caller no longer has to read any of it out of a
  sentence; the sentences are the same, and a caller that asks for none of it sees no
  change.
- On Windows, a program named without a folder is looked up on `PATH`, as on Linux and
  macOS. A program of yours that imports a Moxi package finds programs as it did before;
  the README says which programs are Moxi's own.
- Programs start with the environment the command was given: the command `moxi run`
  runs, and a child of `moxi.proc.tie` given no `env`, get a copy of it.
- The README's install example is `moxi install memory`. Before, it was
  `moxi install comms`, which `moxi install` refuses while the catalogue marks comms
  unreleased.
- `moxi uninstall <module>` in a uv tool environment now checks that it can remove the
  package before it runs the module's teardown: uv on PATH, a uv new enough for the call,
  and a receipt it can write back. A no stops it with nothing changed, and names the fix.
  Before, the teardown, units and skills went first, and the module was left installed
  without them. A package step that fails all the same now names `moxi install <module>`,
  which sets them up again.
- `moxi.github`, new: the GitHub repository (`owner/name`) a git remote names, and
  whether a value is an `owner/name`, for any module that needs either. It reads every
  form cloud's own reader read, an SSH host alias included when asked (`ssh -G`, at most
  3 seconds; without `ssh` an alias names none), and `ssh.github.com`, GitHub's SSH host
  on port 443, in either SSH form and as what an alias leads to.
- A timer's gate, `moxi run`, skips its runs while the timer's pause record (in the
  core's state directory, `pauses/<module>-<name>.json`) holds an entry that is kept or
  whose end is ahead: one run line with the new result `paused`, exit 0 (a skip under
  `--condition`), and the runs go on past the end with nobody acting. A record that
  can't be read runs nothing, with an `unreadable` line that names it in `pause_file`. A
  daemon's gate never reads one. `moxi.units` writes and reads the records
  (`put_pause`, `end_pauses`, `end_all_pauses`, `pauses`, `pause_records`, `pause_of`),
  `moxi.units.status` gives each timer's `pause`, and `moxi doctor` shows a pause row
  and names an unreadable record.
- `moxi.terminal.pasted_line(words)` is the one line that runs `words` when a person
  pastes it into this system's shell: a POSIX shell's on Linux and macOS, PowerShell's on
  Windows. The command `moxi config` gives when it leaves a change for the operator is
  that line. On Windows the line runs the same in Windows PowerShell 5.1 and in PowerShell
  7.
- `moxi.files.Onward.lines` no longer hashes every line it yields: `mark()` hashes the
  last one when it is taken. A read from the start is about a third faster, and a mark is
  the same to the byte as before.
- A table hook's `file()` that raises a `ConfigError`, a `ValueError` or a held lock no
  longer ends `moxi config set` or `unset` of a row, or `moxi config <module> show`, in a
  traceback. The change is refused as the file's (exit 2, or 75 for the lock), naming the
  whole key `<table>.<row>`, for the person and an agent alike; `show` lists the table as
  one that can't be read (exit 1). A lock held while the change is judged refuses an
  agent's change at once (exit 75).
- The install's source record and the skill placer now read git through `moxi.git`, so a
  `GIT_DIR` or another of git's own variables in the shell no longer points them at
  another repository.
- New public module `moxi.git`: `run(root, *args)` runs git and returns an `Answer` that
  tells five things apart: git exited 0, git failed, the folder is in no repository (with
  `tell_no_repo=True`), git ran out of time, and git couldn't be started. The folder given
  decides the repository, whatever `GIT_DIR` and its like say, and git asks no question
  unless `asks=True`. `env`, `without_repo` and `find` give the environment and the program
  to code that has to start git itself.
- `moxi.proc.run` takes `no_window=True`: on Windows the command gets a console with no
  window, so one started by a process without a console opens none. It does nothing
  elsewhere.
- Helper processes start with `-P`, so they run the same from every folder. A Windows
  task is written as `pythonw.exe -P -m moxi run ...`; one written before still reads as
  Moxi's own, and a module's next `moxi install` writes the new form.
- In a plain environment `moxi install` runs the same from every folder: it reads your
  own uv settings, and a relative `--from` path still starts where you are. An index
  named only in a project's own `pyproject.toml` or `uv.toml` isn't used by `moxi
  install`; name it in your own uv settings.
- `moxi.proc.run` with `end_leftovers` no longer returns while a leftover it killed still
  runs. A process found by the run's tag stays among those it waits for until it has
  ended; before, one being killed dropped out as soon as its environment read empty
  (Linux shows it so once the process has let go of its memory), so `run` could return
  while it still held its files and ports.
- `moxi config set`, `unset` and `answer` now refuse to turn a timer on from any run that
  fails the person test (`moxi.terminal.person()`): an agent session, a run with no
  terminal, or a window Moxi started. The same holds for a daemon's switch (its `switch`
  and its login switch) and for the switch of a foreign timer a module wrapped. Turning
  off, and every other change, is never refused. The refusal names `moxi services enable
  MODULE/NAME`, which asks the operator's approval, when services is installed and can
  turn the unit on; else, as for a daemon's login switch, it says the turn-on is the
  operator's, at their own terminal. The Settings page's own
  write passes for a page signed in at the person's terminal: its child carries
  `MOXI_UI_PERSON=1`, which counts only when no agent is above it and ui's shell is the
  first Moxi program or unit the process walk meets. `moxi.units.timer_turned_on`,
  which served the old refusal, is gone.
- `moxi install`'s "Turn it on?" for a new timer, its install questions whose key is a
  timer switch, and the `--units-only` hold now ask only a run that passes the person
  test. A held timer's line names the way to it: with services installed, `moxi install
  MODULE`, which writes it off, then `moxi services enable MODULE/NAME`; for a timer with
  no switch, or without services, the operator running the units-only write at their own
  terminal. An install with no terminal behaves as before: a new timer is written off with
  the line that turns it on, and `--units-only` holds a timer that would run (exit 3).
- New in `moxi.modules`: `CLAUDE_KEEP`, the `CLAUDE*` names that are the user's own
  Claude Code configuration and sign-in; `SCRUB_PREFIXES` and `SCRUB_NAMES`; and
  `scrub_claude(env, *, is_windows=...)`, a copy of an environment without a Claude Code
  session's stamps: every `CLAUDE*` name but those in `CLAUDE_KEEP`, and `AI_AGENT`, names
  compared without case on Windows. The launcher's scrub and sessions' cloud pulls use it.
- A module can keep a change of its settings for the operator. Its announcement's new
  `CONFIG_FENCE` (`"package.module:function"`; `moxi modules --json` lists it as
  `config_fence`) is given the settings as they stand and as the change would leave them,
  and returns what only the operator may do, or None; a table hook's new `person_only` and
  `preview` do the same for a row. From a run that isn't the operator's, `moxi config set`
  (with `--add` and `--remove`), `unset` and `answer` write nothing and ask the operator
  through the launcher's shared approval (exit 75); after a yes, the same command with
  `--request ID` makes that change once. Where nobody can be asked, or the fence can't be
  read, the change is refused (exit 3) with the command for the operator to run.
  `moxi.config.person_only` gives a fence's words. A module with no `CONFIG_FENCE` changes
  nothing.
- New `moxi.files.windows_retry(step)`: calls `step`, and on Windows tries it again while
  it raises `PermissionError`, for as long as `replace` does, so a read of a file another
  process replaces waits out the replace there. Elsewhere it calls `step` once.
- New public module `moxi.mentions`: the names in a text that Claude Code or Grok would
  attach because an `@` comes before them, and the text written so that the harness
  reads them as plain text. `attached(text, harness, lookup)` gives where each such name
  is; `plain(text, harness, lookup)` gives the text with each made plain (inside
  backticks, or quotes where it is already in code, or without its `@`);
  `on_disk(cwd, home=None, second=None)` gives the lookup of what a harness started in
  `cwd` finds on disk, with an optional second lookup for paths the disk doesn't hold
  yet. `FINDERS` holds one reader per harness; a harness not listed keeps its text
  unchanged. The launcher's first-turn preparation uses it.
- On Windows, a read of the placer's ledger that meets another process renaming a new
  ledger into place is tried again for as long as `moxi.files.replace` tries, so `plan`,
  `status`, `targets`, `placed_targets` and the doctor no longer fail on it, nor show
  a false "cannot be read" row. Elsewhere a read error is raised at once, as before.
- `python -m moxi.source write` takes `--run ID`, and `moxi.source.build` a `run`
  keyword: the id of the run that writes, kept in the record as `run`. An updating
  record keeps `since` only from one updating by the same run, so an update started
  after one that was killed starts its own clock, and the doctor no longer calls it
  stalled at once. Without `--run` the record is as before.
- `moxi.harnesses.SigninStatus` gains `who`, the field of a sign-in answer that names the
  signed-in account (Claude's `email`), None for a row whose answer names nobody.
- New `moxi.units.armed_timers()`: a read-only inventory of this account's armed timers,
  with supervisor refs, and a problem when the inventory cannot be read in full (one
  LaunchAgents plist that can't be parsed, for example). It covers user
  and transient systemd timers, scheduled LaunchAgents, and this user's time-triggered
  Task Scheduler tasks outside the Microsoft folder.
- `moxi.owned` gains `tree_problem`, which names the first thing that makes a folder's tree
  unsafe to remove (a nested mount, an entry on another device, a junction or an entry that
  can't be read), and `mount_points`, the mounts inside a folder. `TrashLog.retry` now also
  deletes again an entry whose delete left parts behind. On Windows `delete` clears the
  read-only attribute that stopped a removal and tries once more.
- The core now records the exact text, declaration digest, resolved program and time of
  every module daemon and timer write in `unit-writes.json`; uninstall removes that
  module's rows. A yes to one of install's four timer questions is marked only when the
  terminal person test holds and only for the declaration the question showed.
- New `moxi.units.written(module, name)`, `program(ref)` and
  `put_back(module, name, keep=...)` expose the write record, read the effective program
  past Moxi's unchanged run gate, and copy every affected file before restoring the
  recorded program. Systemd keeps non-program drop-in lines and leaves system drop-ins
  alone; launchd and Task Scheduler restore the whole plist or task.
- A systemd socket daemon's record holds its socket files too, and `put_back` restores
  them. `put_back` always returns a `PutBack`: a failed copy, restore or read is its
  `problem`, and it is `ok` only when nothing it left (a system drop-in, one it can't
  read) may still set the program. `unit-writes.json` carries a schema version; one that
  can't be read or a newer Moxi wrote raises `moxi.units.WriteRecordError` from
  `written` and is never written over by install, uninstall or the record.
- The catalogue lists browsers, the module for the browser profiles your agents may
  use. The module is marked `unreleased`, and the catalogue's version is 14.
- `moxi.paths.PYTEST_DEBUG_TEMPROOT_ENV` names pytest's temp-root variable, and
  `moxi.paths.TEST_TREE_MAX_BYTES` the room a test run's tree takes below its temp root,
  sockets included.
- New `moxi.units.hold(ref)` and `release(ref)` keep a foreign daemon's changed
  definition from its next start without stopping its current process. systemd uses a
  marked failing condition; launchd and Task Scheduler use disabled overrides.
  `status(ref).held` reports only a hold Moxi placed, and `release` leaves a daemon that
  was disabled before its hold disabled. `hold` refuses a timer. The hold leaves
  `definition(ref).digest` unchanged. launchd may restart the old loaded definition until
  the next login; the other two keep the daemon off after its current process exits.
- `moxi.proc.run` takes `leader_grace_s`: on a timeout it signals the first child alone and
  gives it and the rest of its group up to that long to end by themselves before it signals
  the group (Linux and macOS; on Windows it changes nothing). It is refused with
  `terminal=True`, `leave_tree=True` or `end_leftovers=True`.
- A checkout no longer upgrades an installed Moxi's SQLite store without an explicit
  one-command answer. Stores carry an owner claim outside their numbered schema;
  installed Moxi claims stores it opens for writing, and a checkout claims stores it
  creates. A copy without its `.git` makes new stores but owns none, so each later
  upgrade is refused. A refused upgrade changes nothing and can be allowed for one command with
  `MOXI_CHECKOUT_STORE_UPGRADE=1`, which is removed before children start except for the
  setup child of that same `moxi install` command.
- `moxi doctor` shows a store upgrade refused to a checkout or other loose code as a
  failed row of the module that asked, with the refused command and
  `MOXI_CHECKOUT_STORE_UPGRADE=1` as its fix, so a timer's or a service's refusal is
  seen. Each refusal leaves a note in the core's state that never delays it; the doctor
  removes a note once the store is gone, has the version wanted or is claimed by that
  checkout, the refused code's folder is gone, or seven days pass without a refusal.
- New `moxi.code.Held` and `moxi.code.look` let a long-lived process report whether a
  Moxi file it already loaded differs from the installed copy. The fail-open import
  observer notices updates before later Moxi imports. Installed files are compared on one
  background worker that neither an import nor a look waits for; a look answers `unknown`
  until it ends. A placed plugin copy can be included in the reading. A RECORD newer than
  the process on its first read makes the process `old`.
- An IPC client's send no longer gives up its write-lock wait a few milliseconds before
  its deadline on Windows under Python 3.13 and later.

## 0.1.15 (2026-12-19)

- On Windows, Moxi commands started together on a new machine no longer fail with
  "Permission denied" on the device-id file.
- `moxi install NAME` now installs the modules that are on PyPI. The catalogue this core
  ships no longer marks them unreleased; only comms and statusline keep the mark, until
  the first core release after theirs.

## 0.1.14 (2026-12-18)

- GitHub's Copilot CLI is a harness the core ships a row for, `copilot`: the agent test
  names a command its tools run, lines and pages call it Copilot CLI,
  `moxi.harnesses.own_dir("copilot")` finds its folder (`COPILOT_HOME`, else
  `~/.copilot`), and the terminal record holds `COPILOT_HOME`.
- `moxi.proc.run(..., terminal=True)` takes `keys`, a callable shown the terminal's plain
  text that returns what to type into its input (bytes, or text as UTF-8): on Linux and
  macOS through the pseudo-terminal, written non-blocking, and on Windows through the
  pseudo-console's input, written from a thread of its own. A write never holds the run
  past its deadline, nothing is written at or after it, and what is left unwritten when
  the run ends is dropped. `watch` and `keys` are now also called after each 0.25 s with
  nothing read, so they see a still screen. `keys` without `terminal=True` raises
  `ValueError`; without `keys` nothing is written, as before.
- `moxi.proc.run` takes `leave_tree=True` for a command whose own process is the only
  one the run may end. It waits on that process through temporary output files, leaving
  every process the command started alone after an exit, timeout or interrupt. On
  Windows, the command starts without opening a console window.
- `moxi.files.shared_lock` holds a lock file shared: readers don't block each other, and
  `lock` and readers exclude each other, on Windows, macOS and Linux.
  `moxi.files.lock_held` says whether a process holds a lock file through `lock`, and
  creates nothing.
- New `files.open_onward`, with `Onward`, `Mark` and `HEAD_BYTES`: a forward read of one
  file from a kept position, yielding raw complete lines with their starts and resuming
  only after checks of the file's identity, size, head and optional tail.

- New `moxi.units.definition(ref, *, runner=None)` and its record `moxi.units.Definition`:
  what runs and when for one unit, as its supervisor holds it, read only. On systemd it is
  the loaded timer's schedule and its services' commands, working directory and
  environment, with `NeedDaemonReload` and without a wrap's gate; on launchd the label's
  plist; on Task Scheduler the task's XML. What changes at each run is left out, so
  `Definition.digest` changes only when the definition does. A unit it can't read gives
  `problem`, never an error.

- New public module `moxi.words`: text cut into words, each folded by case and accents,
  so searches agree on what a word is. A character separates words when its category is
  a separator, punctuation or a symbol, or a control, format or surrogate character; any
  other is folded by its canonical decomposition without combining marks, then case
  folded. `fold(text)` gives the text with each word folded and each separator a space,
  `cut(text)` its words, folded, each once, in order, and `separates(ch)` whether one
  character separates words. rounds' ruling search uses it.
- The config reader now leaves out, with a warning, an unknown key or group that
  another copy of the same module installed on this machine declares, and still
  refuses every other unknown key, so typos are caught at start. Each copy records
  the keys it declares in `STATE/moxi/keys.json` when its module settles, on a
  `moxi config` verb, and in the doctor's settings check; an entry counts only
  while that copy is still installed as it was, and an editable copy records
  nothing. `moxi config <module> check` and the doctor's settings row show a key
  left out this way; `moxi config set` still refuses a key this copy does not know.

- New `moxi.owned`: the reads and removal steps for a folder a program made and owns.
  `Processes(skip=, reads=).using(paths)` names each process of the user's whose working
  folder, open files, mapped files, argument words or environment values reach a path
  (on Windows the open files are read in a child process, bounded by
  `OPEN_FILES_TIMEOUT_S`); `changed_since(place, since_s)` names the first entry that
  changed after a moment; `move_to_trash(place, trash_dir, name)` renames a folder into a
  trash folder and deletes it there, or gives `NotMoved`; `TrashLog(trash_dir, log_file)`
  writes the lines around that move and `retry` deletes again an entry its log names with
  no delete line; `delete` deletes a tree following no link and leaving an entry on
  another device. Rounds' sweep and removal now call these.
- New core setting `accounts`: one row per account of a harness (`id`, `harness`, `name`,
  `home` and `default`), for several sign-ins of Claude Code or Codex, each in its own
  folder. A row is refused for a bad or repeated id, a harness whose home variable does
  not move both its transcripts and its sign-in, a second default of a harness, several
  rows of a harness with no default, or a home that is another's or inside it. No row
  ships: with none, each harness has one account at the folder its variable gives the
  reading program, as before.
- New `moxi.accounts`: `listed`, `default`, `by_id`, `account_for_path` (the account whose
  folder holds a path), `env_for` (the home variable a child process needs), `configured`
  and `path_key`, the one rule account paths are compared by (`~` expanded, absolute,
  links followed, case folded on Windows and macOS).
- The harness table's shipped rows gain `accounts` (true for `claude` and `codex`) and
  `signin_status` (`claude auth status` for `claude`), on `moxi.harnesses.Facts`, with
  `moxi.harnesses.SigninStatus`. A setting row gives neither.
- New `moxi.harnesses.binary(name)` and `install_place(name)`: a harness's program on
  PATH, else where its own installer puts it under the home (`~/.local/bin/claude`).
- The placer places built-in skills and agents into every listed account's folder of
  Claude Code and Codex, one step each after the items' own (`plan`), and writes a folder
  reached through a link once. `Harness` gains `more_skills`, `more_agents` and
  `account_dirs(kind)`.
- The write guard's harness places cover every listed account's folder.
- `moxi doctor moxi` warns of a refused `accounts` setting and of a listed account whose
  folder is gone, not a folder, or can't be read.

- New `moxi.source`: an environment installed from a source tree records which trees and
  commits it came from in `moxi-source.json` in its root, written by `python -m
  moxi.source write --root PATH [--repo PATH] [--branch NAME] [--paths P ...] [--update
  TEXT] [--state updating|done|failed]` run with the environment's own Python (a temp
  file renamed into place, with the old record's mode or else the umask's). `--root`
  repeats, and `--repo`, `--branch` and `--paths` belong to the `--root` before them, so
  each tree an environment was built from is recorded with its own repo, branch and
  paths (relative to the top of its checkout: a subfolder install is the checkout's top
  with the subfolder as a path). `build()` takes, per root, a path or a mapping with its
  own `repo`, `branch` and `paths`. `read()` reads it (None with no file, `SourceError` naming
  the file and the fault otherwise); `carries(repo, commit)` says whether a finished
  record's source of `repo` holds `commit`; `behind()` gives, per source, the commits on
  its branch since its commit that touch its paths and the oldest one's time. Git runs
  from an argv list with a 10 s timeout.
- `moxi doctor` has an `install source` row on module `moxi`, after the setup versions
  row, when the environment holds a source record: `ok` when level with its branch; a
  warning when behind it (the record's update line as the fix), built from uncommitted
  changes, unreadable by git, or updating now; a failure for a record that can't be read
  or an update that didn't finish (failed, or running for 10 minutes or more).
- `moxi version` adds `source <branch> <commit> (level)` or `(behind by N)` for each
  source of the record.
- On Windows, `moxi.writes` no longer judges a write by NTFS's name for a deleted item.
  When a path is resolved while its file or a folder on it is being removed, Windows can
  give `\$Extend\$Deleted\<id>` as its real name, so the test fence and the core's
  write guard refused a write inside an allowed folder as outside it. Such a resolution is
  now read back from the path the call passed, its deleted part's parent resolved again.
  Where the deleted part or any name after it is a symlink or junction, the deleted name
  stands, so a link can't carry a write out of an allowed folder.

- On Windows, `files.append_record` retries each log open for up to the same second as
  `files.replace`, so an append that overlaps another writer's rollover rename waits and
  writes instead of failing. A real access denial now raises after that retry rather than
  at once.
- `files.lock` with `nested=True` and `edit_toml` with a timeout no longer give up a few
  milliseconds before the timeout on Windows under Python 3.13 and later.
- `moxi.units.register_task` takes `enabled` (default true), written as the task's
  `Settings/Enabled`, so a tool can register its task off until a person turns it on.
  The read-back check reads `Enabled` too: a task that reads back otherwise is put back
  and raises, as for its mark, times, priority and limit.
- `moxi.units.remove_task` can call `on_owned` after the task's mark matches and before
  it ends the task, so a tool can remove its registry row without touching a row for a
  task another source owns.
- New `proc.children(proc)`: the live direct children of the process a `ProcId` names,
  as `ProcId`s ordered by start time, then pid, on Linux, macOS and Windows. A process
  whose parent pid names an earlier holder of the pid, a zombie and a child that ends
  during the read are left out, and grandchildren are not listed. It answers `[]` for
  none, and None when the process is not alive before or after the walk, or a child's
  start time or the process table can't be read.
- `proc.process_env` answers on Windows too, through psutil, which reads the process's
  current environment there: a variable it set or removed since it started is seen.
  Linux and macOS still read the environment it started with. Before, it gave None on
  Windows.
- `proc.identity`'s docstring now says that on Windows an ended process can still be
  named while a handle on it is open, and `alive` says whether it runs.

- Announcement schema 5 adds a daemon's optional `stop_command`. On Windows, the Task
  Scheduler backend resolves that console script inside Moxi's tool environment and runs
  it before the scheduler's hard `/end`, so a daemon with a private control channel can
  finish a bounded graceful stop without trusting the working directory or `PATH`.
- New `moxi.paths.pi_path(value, env, *, tool=False, windows=None)`: a path as Pi reads it
  before it joins it to its working directory, the one reader for every guard and module
  that judges a path Pi opens. On Windows a Git Bash, MSYS, Cygwin or WSL drive path is
  that drive's; `~` and `~/x` are placed under the home Pi finds, joined as Node joins
  them (a bare `~` is the home itself, and a trailing separator stays); a `file://` URL
  is the path Node's URL parser and `fileURLToPath` make of it, a host spelled in
  fullwidth letters or holding a soft hyphen that maps to `localhost` included. The tool
  form (`tool=True`) first makes odd spaces plain and drops one leading `@`, as Pi's
  tools do. It raises `LookupError` for a path it can't place: no home, a URL Node
  refuses, and on Windows a URL whose host Node rewrites (an IPv6, international or
  numeric one other than a plain dotted IPv4 address). `pi_agent_dir` reads through it,
  and its `LookupError` names the variable only when the variable was set.
- On Windows, `proc.run` with `end_leftovers` waits, after it terminates the run's job,
  up to `grace_s` (`KILL_GRACE` when None) for the job to hold no running process, so it
  returns only once the job's processes have exited; a job already empty costs one look,
  and one still holding processes at the grace is logged as a warning with their count.
  `_win.Job.running()` reads that count.
- `moxi install <module> --from <checkout>` no longer lets the checkout's uv sources pull
  in Moxi's own distributions. Before, a `--from` of a module in a clone of Moxi's repo
  reinstalled `moxi` (and any sibling module) editable from the clone under the running
  command, which then stopped with `ModuleNotFoundError`. Now the install's uv call
  ignores the sources of every Moxi distribution it can't vouch for
  (`--no-sources-package`): the installed `moxi` satisfies the module, or uv takes a
  released version from the index, or uv fails and the install says which `--from` to
  add. A third-party module's own sources still apply, apart from one case below. In a
  uv tool environment the names join the receipt's `no-sources-package` list, so a later
  install or `moxi uninstall` that re-runs the receipt keeps them. A `--from` by git or
  other URL of a workspace whose module needs siblings Moxi doesn't list fails with uv's
  "not a workspace member"; the install then says to clone the repository and give the
  module's folder to `--from`. Once a uv tool environment's receipt holds the list, uv
  drops every workspace's membership in that environment, so a third-party module given
  as a folder whose workspace siblings come from its workspace can't be installed there
  (and one already there stops a later install that adds names to the list); uv refuses,
  nothing is swapped, and the install says to put that module in a separate uv tool
  environment. This needs uv 0.9.26 or later; an older uv is named before the call.
- `moxi install` and `moxi uninstall` import no more of moxi once their uv call has run,
  so an install whose uv call upgrades moxi still runs each module's settle step, in a
  fresh process, and finishes. When run from a terminal, this includes the terminal and
  agent modules the final report can reach on every system.
- Recovering a moxi that an earlier `--from` swapped for an editable copy of a checkout:
  reinstall it from the index. In a plain environment, `uv pip install --reinstall moxi`.
  For the uv tool, `uv tool upgrade moxi --reinstall-package moxi --no-sources-package moxi`
  keeps the tool's modules. If uv refuses it with "not a workspace member" (a module from
  the checkout needs a sibling from it), `uv tool install --reinstall moxi` works but
  removes every module from the tool; install them again with `moxi install`.
- New `moxi.paths.pi_agent_dir(env)`: Pi's agent folder, `PI_CODING_AGENT_DIR` else
  `~/.pi/agent`, read by Pi's own path rule: `~` and `~/x` under the home Pi finds
  (`USERPROFILE`, else the profile folder, on Windows), a `file://` URL as the path it
  names, and on Windows a Git Bash, MSYS, Cygwin or WSL drive path (`/c/x`, `/mnt/c/x`,
  `/cygdrive/c/x`) as that drive's; `~user` is taken as given, as Pi takes it. It raises
  `LookupError` for a `file://` URL Pi can't read.
- The write guard counts Pi's agent folder as a harness home: a write there from Moxi
  code while a pytest run is active is refused, at `pi_agent_dir`'s folder from the
  account's home and, in a process no test could have chosen, from its
  `PI_CODING_AGENT_DIR` or `HOME`. The refusal's fix names `PI_CODING_AGENT_DIR` beside
  `CLAUDE_CONFIG_DIR` and `CODEX_HOME` as a harness home's own variable.
- The harness table ships a row for Pi (`pi`, display name Pi): program `pi`, its own
  folder `~/.pi/agent` moved by `PI_CODING_AGENT_DIR`, and tool marks `PI_CODING_AGENT`,
  `PI_SESSION_ID` and `PI_SESSION_FILE`. The agent test names a run under Pi, the
  terminal record keeps `PI_CODING_AGENT_DIR` as it keeps the other harness homes, and a
  person's `harnesses` row may widen Pi's as it does any shipped row's.
- `moxi.modules` compiles the patterns that check an announcement's names on their first
  use instead of at import, so a hook that loads an absent module no longer pays for
  them: about half a millisecond off the hook path.
- `moxi doctor --costs` no longer measures a daemon process that has ended but is still
  listed (on Windows while a handle on it is open, elsewhere a zombie): its cost rows read
  `process <pid>: has ended`.
- The POSIX IPC client keeps its socket non-blocking after it connects. A timed call
  whose request fills the socket's write buffer now times out on macOS instead of
  hanging; untimed reads and writes wait for the socket to become ready.
- New core setting `dependents`: Python environments outside this install that hold Moxi
  packages and read the same config files, one row each (`name`, `env`, optional `sync`),
  empty by default. `moxi doctor` gives one `dependent <name>` row on module `moxi` for
  each: it compares each Moxi distribution there with this install's (version, then the
  `RECORD` files' paths and hashes; an editable copy by its source files), runs that
  environment's own `moxi config <module> check` only for what differs, and is `fail`
  when a reader there refuses this install's config, `warn` when code differs, a key is
  left out, a module doesn't load there or the check can't run, else `ok`. Its fix is the
  row's `sync`, then a restart. A bad row is one `warn` row `dependents` and is skipped.
  New module `moxi.dependents` (`rows`, `roots`, `check`, `compare`, `probe`).
- A module installed in an environment the `dependents` setting registers is no longer a
  stray: `moxi` doesn't tell it and `moxi doctor` has no stray row for it. A core config
  that can't be read leaves every stray in.
- `moxi.proc.run(..., terminal=True)` runs a command on a private 120x40 pseudo-terminal
  (a ConPTY pseudo-console on Windows) and returns a `TerminalRun`: exit code, plain-text
  output and how it ended (by itself, a `watch` callback, or the deadline). New with it:
  `proc.plain_text`, `proc.terminal_here` and `proc.NoTerminal`.
- The catalogue lists cloud (`moxi-cloud`), which sets up a Claude Code cloud session
  with your chosen Moxi modules and the project's data, marked `unreleased`. Its version
  is 12.
- Windows: `moxi.proc.alive` no longer reads a process that has exited as alive. psutil
  can still list such a process while some handle on it is open, so `alive` also opens
  one of its own and takes the end the system signals on it.
- macOS: the agent test takes a framework build's `Python.app/Contents/MacOS/Python`
  for a Python interpreter. That build's `bin/python3.x` starts it with its first
  argument replaced, so a pytest run, or a Moxi program run by that Python, read as
  neither, and a test kit's named run never stopped the climb.
- Windows: `moxi.proc.spawn(..., cap=)` starts the child suspended and lets it run only
  once it is in the cap's job, as `run` does, for every lifeline and `detached=True`. A
  child that ran first could start a process outside the job, so a venv's `python.exe`
  could leave the real interpreter neither limited by the cap nor ended with the job.
- New `moxi.units.is_listener(sock)`: whether a socket the supervisor passed (systemd,
  launchd) is listening. On macOS, which refuses `SO_ACCEPTCONN`, it reads the TCP state
  from `TCP_CONNECTION_INFO`; elsewhere `SO_ACCEPTCONN`. A read the system refuses, or an
  answer too short to hold the state, raises `OSError`.
- New `moxi install <module> --units-only [--replace]`: writes an installed module's
  units alone, in a settle child under the core lock, skipping the catalogue gate and the
  index, with no home move, `SETUP`, `setup.json` write, skills, questions or listeners.
  It restarts a daemon only when its own unit text changes, and says when the units are
  current. A timer whose switch reads off is written and recorded by anyone; one whose
  switch reads on, or that has no switch, is written only when the person at the
  keyboard says yes, and is otherwise held with one line naming the command (exit 3). A
  kept timer with no `units.json` entry has its entry written. Any other option with it
  is refused (exit 2), and so is a module not installed here (exit 3).
- `moxi.units.write_fix(module, replace=False, shared=None)` builds that command, or with
  `shared` the three commands that turn a shared switch off, write the units and turn it
  on again. `apply` takes `cleared`, the timers `--units-only` cleared: a timer `add` or
  `change` it doesn't name is left as it is, silently.
- The held lines of a switched timer (`is new`, `changed`, and a shared switch reading on)
  name `moxi install <module> --units-only` in place of `moxi install <module>`.
- `moxi doctor` names `moxi install <module> --units-only` (with `--replace` where it
  named `--replace`) for a unit that is not installed, stale, or no longer declared, in
  the shared-switch fix, after a failed `UNITS_FROM`, and in the units PATH rows, in
  place of `moxi install <module>`.
- `moxi config set` and `config answer` that leave a timer's switch on while its unit is
  not written yet print `<module>/<timer> is not written yet; moxi install <module>
  --units-only writes it` (the shared form for a shared switch); under `--json` the line
  is added to `units`.
- Every units remedy for a unit the plan would add, change or remove names `moxi install
  <module> --units-only` (through `write_fix`): `status`'s detail for a missing unit or
  socket and launchd's plist with no `Sockets`, a start or stop of a name with no unit
  written, a foreign file's `--units-only --replace`, the PATH fix of systemd and launchd
  units, and the line after a removal, a dropped socket or a launchd boot-out that the
  supervisor refused, and `moxi config set`'s line when `UNITS_FROM` failed. A remedy for a
  unit whose text is already written stays as it was.
  is added to `units`. `moxi.units.unwritten_timers(module, key)` gives those lines to a
  module that changes a switch itself, as `moxi services enable` does.
- The full install's question about a new timer's switch is asked only when someone is at
  the keyboard (`moxi._settle.keyboard`): an agent holding a terminal is not asked, and
  the timer is installed off.
- The memory gate counts what running scopes can really take. A scope whose starter
  declares a line (`Cap(..., line=True)`, a run cap with a `high_mib`) counts up to its
  MemoryHigh, not its MemoryMax, where its `memory.high` is set; the gate reads the
  Descriptions in one `systemctl --user show` call, and a failed call counts every scope
  to its MemoryMax as before. `admit` takes `commands`, the job scopes of running short
  moxi commands by verb (`check`, `finish`, `merge-target`): a `finish` or
  `merge-target` scope counts no room. It takes `expect_tags`, a reader of the running
  checks' expected peaks by run tag, called at most once a reading and only when a run
  scope or a `check` command's scope is counted: a check's run scopes, matched by the
  `MOXI_RUN_TAG` of their processes, count once, by the lower of their rooms and the
  expected peak less their use, and its `check` command scope counts nothing while the
  run has a scope. A scope no peak matches counts by its own bound. `expect_mib` is now
  the lowest bound, never above MemoryMax. New `kept_mib`, `VERBS`, `PeakReader`, and
  `Room.run_tag` and `Room.peak_mib`. The count is never above the old one for the same
  readings, and the gate still ships off.
- A scope's Description is `moxi cap; ` and its fields: a lined scope's is
  `moxi cap; line; waiter <pid>:<ticks>` or `moxi cap; line; no waiter`, the waiter
  field last, and an unlined scope's is unchanged. The reaper reads it through one parser
  (`moxi._cap.described`), shared with the gate, and ends a lined scope whose waiter is
  gone; an older reaper reads a lined scope as one with no waiter and leaves it alone.
- `paths`'s `__all__` is kept one per line in sorted order, between `keep-sorted` marks;
  `tests/test_keep_sorted.py` checks it. Nothing it does changes.
- New public module `moxi.archives`: archive folders a module reads after its live
  folders, each tested before anything touches it. `archive_answers(paths, fresh=False,
  wait_s=5.0)` tests every folder it holds no kept answer for at once, one child process
  each, and waits once; a folder that is absent, isn't a directory, fails or doesn't
  answer in time is offline with its reason, and an answer is kept 60 seconds per
  process. `first_holding(live_dirs, archive_dirs, probe, ...)` asks the live folders in
  order, then tests the archive folders together and asks each that answered, stopping at
  the first that holds the item; its `Holding` names every folder reached, the offline
  ones, and whether the item may be in one of them (`unknown`). `absolute(path)` is the
  one text rule for an absolute path, the same on Python 3.12 and 3.13: `/...` on Linux
  and macOS; on Windows a drive path (`E:\old`) or a UNC path (`\\nas\old`), never a
  rooted path with no drive, a drive-relative path or a device path. `archive_below` and
  `archive_related` compare a path with an archive by text alone, folding case on Windows
  and macOS; on Linux and macOS a leading `//` reads as `/`. `held_tests()` holds the test
  for a test's block. sessions' archive folders use it.
- New public module `moxi.memgate`, the memory gate a queue launch asks before it starts.
  `admit(need_mib)` admits a launch only when the available memory, less the room every
  running Moxi scope may still take (its expected peak, else its MemoryMax, less its use,
  page cache left out), less its need, leaves `memory_gate.reserve_mib`, and on Linux the
  memory pressure (`some avg60`) is at or under `memory_gate.psi_some_avg60_max`. An
  admission holds the gate's lock, in the core's state directory, until its scope shows,
  its launch fails (`release`) or 30 seconds pass; a launch that finds it held waits. Off
  Linux the gate reads the available physical memory only. New settings
  `memory_gate.reserve_mib`, `memory_gate.psi_some_avg60_max` and
  `memory_gate.job_need_mib`, all 0: the gate ships off and admits every launch.
  `cap_policy` reads them with the `memory_cap.*` keys. `moxi doctor` shows the gate's
  figures and last reading.
- A daemon may declare `slice = "moxi-<group>.slice"`, and its systemd unit is written
  with `Slice=`; launchd and Task Scheduler ignore it, and `moxi doctor` names each such
  daemon and whether its supervisor reads the slice. The key comes with announcement
  schema 4; a module announcing less that gives it is broken with the reason.


- Named-zone time conversion no longer depends on the C library's timestamp range on
  Windows, so years 0001 through 9999 read there as they do elsewhere.
- `moxi.proc.last_interrupt()` reads the record `run` keeps when a
  `KeyboardInterrupt` ends its wait (the command, the child's pid and when):
  a caller that catches the interrupt can say which run was under way. The
  interrupt is raised on as before.
- New `moxi.files.is_private(path)`: whether a path is owned by this user and grants
  access to no one else. On POSIX the owner must be this process's user and no group
  or other permission bit may be set; on Windows the owner must be this user's SID
  or this token's default owner and every granting entry of the effective access
  list must name this user, inherited entries counted.
- New `moxi.proc.tie(args, **options)`: start a child with whatever `Popen` options
  the caller needs, tied to the caller's life. It returns the `Popen`, whose
  `lifeline` has `close()`, as `spawn`'s child does: closing it or the caller ending
  ends the child and, on POSIX, the descendants the watchdog has seen (SIGTERM, then
  SIGKILL two seconds later), without changing the child's group or session. On
  Windows the child starts suspended and runs only once it is in a kill-on-close Job
  Object, so what it starts, a launcher's real program included, is in the job too.
- New `moxi.proc.Handle`: a handle on one process that a reused pid cannot stand in
  for. `Handle.open(pid, started)` takes the system handle first (a pidfd on Linux,
  a kqueue watching for the exit on macOS, a process handle on Windows), then checks
  the start time it reads against `started` and refuses a process that started at
  another time. `wait(timeout_s)`, `ended()`, `end(grace_s)`, `fileno()` where the
  system has one, `close()` and a context manager. On a Linux Python or kernel without
  pidfds the handle polls the pid and its start time and has no `fileno()`.
- The catalogue lists directories (`moxi-directories`), named directory kinds such as
  media, marked `unreleased`. Its version is 10.
- The `moxi` command prints a character its stdout can't encode as a backslash escape
  instead of raising. A Windows stdout that is piped or redirected is cp1252, and a line
  naming a folder such as 写真 raised there and lost every line after it, in every
  command (`moxi doctor` included). A stdout that writes surrogates back as bytes (a
  Windows pipe, a C locale) still does, a handler set through `PYTHONIOENCODING` is kept,
  and a caller passing `argv` in process keeps its streams.
- The catalogue lists remote, which runs commands on recorded machines in work
  directories that clean up even when the sender stops. The module is marked
  `unreleased`, and the catalogue's version is 10.
- `moxi.proc.run` and `spawn` take `cap=`, a memory cap: a `Cap` (MemoryMax,
  MemorySwapMax, a MemoryHigh for a run only, its group, its kind, run or job, and its
  unit's name, the kind's own when not given) or a `CapPlan`. `cap_plan` picks the backend: a `systemd-run --user
  --scope` in `moxi-<group>.slice` where a user manager delegates memory, a job object
  with a memory limit on Windows, and elsewhere the watch, `moxi.capwatch`, which ends a
  run's tree past its figure. The command keeps its own pid, and with `cap=None` nothing
  changes. A cap that can't be made raises `CapError` and starts nothing.
- A scope or watch is bound to the process that started it: a binder in the scope
  (`moxi._bind`) ends the scope through `cgroup.kill` when that process ends, by any
  death, and on Windows the capped job is kill-on-close. Where the user manager is older
  than 253 and takes no `OOMPolicy=kill`, the binder sets a run scope's
  `memory.oom.group`, so a run past its MemoryMax still ends whole; where it can't, the
  run is refused with `CapError` and nothing starts. `reap()` ends any Moxi scope
  whose starter is gone, before each capped start and from `moxi doctor --fix`.
- `capped_here()` says which cap can end this process: a cgroup's `memory.max`, a job's
  memory limit or a live watch. `capped_argv()` is a capped command line for a caller
  that execs into it.
- `moxi._win.Job` takes `memory_mib`: past it the whole job ends with `MEMORY_EXIT`,
  even a process that caught the failed allocation. A cap's job is named
  `Local\moxi-cap-<kind>-<pid>` (`cap_job_name`), so `cap_job_limit()` finds it from a
  descendant even past a launcher's own job. The root's environment carries
  `MOXI_CAP_JOB`, the name of a cell holding the root's pid (`Job.name_root`), so a
  process whose parent has ended finds the cap's job too.
- The core's settings gain `memory_cap.required`, `memory_cap.tests`,
  `memory_cap.static_max_mib`, `memory_cap.dev_scopes`, `memory_cap.checks` and
  `memory_cap.tests_max_mib`, read by `cap_policy()`, all false or 0 as shipped, so no cap
  is on until your config turns it on. The core makes no cap of its own: a starter
  passes one where its setting is on.
- `moxi doctor moxi` shows the memory cap backend this machine gets and what it
  measures, `required` and the caps that are on; on the scope backend the `tests`
  group's figure and use, and any Moxi scope whose starter is gone. `moxi doctor --fix`
  ends those.
- `moxi.units` starts a one-off job in the user's desktop session on launchd
  (`start_in_session`) and says whether that session exists (`has_session`), through its
  fence: a process started from ssh on macOS that needs the login keychain runs there.

- `moxi.proc.end_tree(identity)` ends the process a `ProcId` names and every
  descendant on every system, TERM first, then KILL after a grace, and signals nothing
  when the pid no longer names that process. `spawn`'s own end of a watched child that
  could not be watched uses it.
- `paths.windows_dirs(env)` is public: the user's roaming and local application data
  folders on Windows, as the core's own roots place them, for a module that looks for
  another program's folders there.
- The write guard lets a run write into its own checkout and that checkout's environment
  wherever the checkout sits: a run started from a checkout under a module's cache, state
  or data folder writes its bytecode, caches and build files there, as it would anywhere
  else. The checkout is the nearest folder with a `.git` entry at or above the folder the
  process started in (`moxi._mark.start_dir`); the environment is `sys.prefix` when it is
  inside it. The rest of that real place is still guarded. A real place inside the
  checkout or at its path is still guarded too, except inside the environment when the
  environment sits in it: with a home kept in git, a venv under a real place in that home
  is not guarded. `MOXI_REAL_PLACES` hands these places down in the group `own`.
- A write relative to a directory descriptor is not seen. `open` and `os.open` given
  `dir_fd` report the relative path and not the folder the descriptor stands for, so the
  guard judges that path against the working directory. A write by an absolute path, or
  one relative to the working directory, into a real place is still refused.
- One harness table (`moxi.harnesses`): each harness's name, display name, programs, home
  variable (`own_dir_env`), own folder (`own_dir`) and tool marks. The core ships rows for
  Claude Code, Codex, OpenCode, Grok Build, Muse Code and Antigravity (the agy CLI) in
  `moxi._harness_rows`, and the `harnesses` setting's rows join them: a new name adds a
  harness; a shipped name's row may rename it and add programs and tool marks, and its
  home variable and folder are not read. A program or mark another shipped harness has is
  not read from any row. `built_in()`, `table()`, `known()`, `display_name()` and
  `own_dir()` read it; `known()` falls back to the shipped rows when the settings can't be
  read.
- The agent test and the walk read the table's programs and tool marks, the setting's
  rows' too. Grok, Muse and Antigravity are named: `grok`, `muse` and, for an `agy`
  process, `antigravity`. `walk()` and `agent()` read the core config once per call.
  `moxi._mark` keeps the names of the start environment (`start_names`) in place of
  `TOOL_MARKS` and `tool_marks`, and `Run.here()` takes the table's rows. `_walk.HARNESSES`
  is gone.
- The terminal record's set takes its harness names from the shipped rows' home
  variables, so `GROK_HOME` joins it; a record written before lacks it, and on a machine
  where it is set the next typed command records again. The doctor's terminal words name
  an agent by its display name from the table.
- `paths.claude_home` is the folder rule (`paths._own_dir`) over the `claude` row; the
  placer's built-in claude and codex folders come from `moxi.harnesses.own_dir`.
- The `harnesses` setting is labelled Harnesses, and its doc and comment say what a row
  may hold. The doctor warns of each row or key the harness table skips, a row of yours
  with no program and no tool mark, and a program or mark of yours this process's tree or
  start environment holds; one `ok` row lists the harnesses it knows.


- An install question whose setting `needs` a module that isn't present is left alone
  until that module is: install doesn't ask, record or write it, and the line an install
  with no one at the keyboard prints doesn't count it. The Settings page leaves such a
  key out already, so the two agree. `show --json` still marks it, unanswered.
- `moxi config <module> show --json` marks each key that is one of the module's install
  questions with `install`: `{question, answered, suggested}`, the question's text,
  whether it counts as answered, and whether it suggests yes (`QUESTIONS_YES`); every
  other key, and a table's row, has `install: null`. A switch table's entry that is an
  install question carries its own. A key counts as answered by the test an install
  uses to not ask it: `questions.json` records it or the config file sets it. The read
  records nothing.
- `moxi config answer <module> <key> on|off [--by WHO] [--json]` answers one install
  question from outside an install: it sets the key as `moxi config set` does (the timer
  fence included) and records it in `questions.json`, both in one held span, the key
  first. A key that isn't one of the module's install questions is refused with exit 3.
  `--json` prints `set --json`'s object. `answer` is now a reserved name, so no module
  can take it.
- The core refuses a write into a real place while a pytest run is active: an audit
  hook, installed only in a process that can be under pytest, raises
  `moxi.paths.UnfencedTest` (a `RuntimeError`; exit 1 in a CLI) before anything is
  written to the operator's own Moxi folders, or, from Moxi code, to a harness home or a
  supervisor unit folder. Reads, folder creation, resolution and writes anywhere a test
  placed go through, and `MOXI_TEST_REAL_SUPERVISOR=1` lifts it for the unit folders. The
  places are what Moxi's resolvers give from the account's own inputs (its home in the
  user database, logind's runtime folder, the shell's folders on Windows) and, in a
  process no test could have chosen, from its environment, which it hands to every
  process it starts in `MOXI_REAL_PLACES` (`moxi.paths.REAL_PLACES_ENV`). The
  `moxi.paths` docstring says what it refuses and what it can't see.
- `moxi.paths.running_under_pytest()` says why a pytest run is active, or None: a pytest
  variable, `MOXI_TEST_RUN_PID` naming a live pytest run, or pytest's own frame on a
  stack. An imported pytest alone is no run. `moxi.paths.register_fence(is_active)` has
  the guard stand aside while a test kit's fence is active in the process.
- The units fence refuses a real supervisor call where the core sees a pytest run, or
  where pytest is imported: a child a test names in `MOXI_TEST_RUN_PID` is refused too.
- New public module `moxi.writes`: which audit events can write a path (`EVENTS`), and
  what one would write (`from_event(event, args)`, a `Write` with the call's name and
  each path it writes, resolved as the call follows it, or None for an event that writes
  nothing, such as an `open` for reading or a `mode=ro` SQLite connect). `plain(path)`
  reads a Windows long-form path as the plain path it names. moxi-dev's test fence reads
  its write events through it.
- `moxi.names` holds the portable-name rule, the one a project's key and a machine's name
  follow: letters, digits, `.`, `_` and `-` only, starting with a letter or a digit, not
  ending with `.`, and not a Windows device name with or without an extension.
  `portable_fault(word)` says which part a word breaks, or None; `DEVICE_NAMES` and
  `PORTABLE_RULE` give the device names and the rule in words.
- The catalogue lists machines, the record of your machines, marked `unreleased`. Its
  version is 9.
- The package metadata names Linux, macOS and Windows as the systems CI covers.
- On Windows, a named pipe's name now includes its home's runtime directory, so two
  homes of one user no longer share a pipe. After upgrading on Windows, restart sessions
  and daemons that were already running; they still serve under the old name.
- A unit's PATH. On macOS each plist Moxi writes carries `PATH` in `EnvironmentVariables`,
  and on Linux each `.service` an `Environment="PATH=..."` line, taken from the terminal
  record: each folder on its PATH that is a full path, exists, isn't a virtual
  environment's scripts folder and holds no control character, in order, once each, at
  most 65,536 bytes in all. On Linux no line is written while your own environment.d sets
  PATH, so your units keep the user manager's PATH, and while that folder can't be read a
  written unit keeps the line it has. Task Scheduler tasks don't change: they read your
  registry PATH at each start. Each module's next `moxi install` rewrites its units with
  PATH on macOS, and on Linux unless your environment.d sets PATH. A changed unit follows
  its existing upgrade policy: a kept daemon takes the PATH at its next start, and a
  disabled unit is not started. `moxi doctor` gains the `units PATH` row, and a unit row
  names a change only in PATH. `moxi.units` exports `path_source`, `recorded_path` and
  `search_path`.
- `moxi doctor`'s clear hint for a record quotes the key for this system's shell: double
  quotes on Windows, which cmd.exe and PowerShell both read, and POSIX quotes elsewhere.
  A key with a space, such as a repo record under a folder with a space, used to split
  when pasted into cmd.exe.
- The config writer keeps a list of tables as an array of tables. A list whose items are
  all tables is written as `[[key]]` tables (`[[group.key]]` under a group) when the
  file holds no value for the key yet or holds it empty (`key = []`, what removing the
  last row leaves), where it was written as one inline array. A key the file holds as
  `[[key]]` tables is changed row by row: a row that stays keeps its comments and layout
  (3 and 3.0 match as one number); a row changed where it stands keeps its table and
  comments, its keys changed in place, unless a row beside it changed, came in or went
  too, when it is written as a new table; a new row is written as a new table, after the
  last row's own comments; a removed row goes with its own comments (for the first row,
  not the comments above the array); and the text around the array stays. `add_item` on
  such a key, which raised `ConfigError` ("cannot be written as TOML"), now adds the
  row, and `set_many` and `draft_text` no longer rewrite the tables inline. A key
  written inline stays inline.
- `moxi.config.add_item` and `remove_item` take `base=`, as `set_many` does: given, they
  raise `ConfigChanged` and write nothing when the file has changed since the stamp was
  taken.
- `moxi.files.toml_item` makes a value to set in `edit_toml`'s document, a table inside a
  list written inline, so a module writes an inline table without the core's vendored
  tomlkit. An array inside an inline table now stays on one line, as TOML requires.
- A timer takes `stop`, as a daemon does: with `stop = "process"` what its run starts
  detached (`moxi.proc.spawn(detached=True)`) outlives the run. systemd writes
  `KillMode=process` on the timer's service, launchd `AbandonProcessGroup`, and Task
  Scheduler's gate runs with `--stop process`. The key comes with announcement schema 3
  (`moxi.modules.ANNOUNCES`); a module that announces less and gives a timer `stop` is
  broken with the reason.
- Codex's built-in skills folder in the harness table is `$CODEX_HOME/skills`, else
  `~/.codex/skills`, beside its agents folder; it was `~/.agents/skills`, which other
  harnesses (Antigravity among them) read too. The next `moxi install` places each
  module's Codex skills in the new folder and removes its own placements from
  `~/.agents/skills`; a file there that Moxi didn't place is left alone, and a `codex`
  row whose `skills` folder you set yourself keeps it.
  A link the ledger held in place there, made before Moxi placed it (as in a project's
  `.agents/skills`), is dropped from the ledger but stays on disk: remove it by hand if
  Antigravity should not read it.
- The placer takes over a link or junction at a target that no owner's ledger names, that
  git doesn't track, and that already points at the item's source: `plan` reads it `keep`
  (or `update` when its form or link text differs from the one resolved now) where it
  read a refused occupant, and `apply` records it as the owner's. So placements moved by
  hand from `~/.agents/skills` to Codex's folder are taken over at the next install, and
  their old ledger entries, gone from the disk, are dropped. A link elsewhere, a file
  and an unmarked folder are refused as before.
- A module's announcement may name `QUESTIONS_YES`: the `QUESTIONS` keys whose install
  question suggests yes. `moxi install` asks those `[Y/n]`, where an empty answer, `y` or
  `yes` turns the key on and anything else turns it off with the line that turns it on.
  A key `QUESTIONS_YES` names that `QUESTIONS` doesn't makes the announcement broken.
  `moxi.modules.Found` gains `questions_yes`.
- An install with no one at the keyboard (no terminal on standard input, or the agent test
  names a harness) no longer sets an install question's key off or records it: nothing is
  written or recorded, the defaults apply, and the install ends with one line for all its
  modules, "N install choices left at their defaults (no one at the keyboard); review
  them on the Settings page, or set one with: moxi config set MODULE KEY true". A later
  install at a terminal asks them. A key an earlier install recorded stays recorded.
- The agent test (`moxi.terminal.agent()`) stops at the pytest run a test kit names, by
  its pid, in `MOXI_TEST_RUN_PID`, and nowhere else: a process of that run names no
  harness, so a test run started in an agent's session answers as one in CI. A process
  called `pytest` that no such value names, a value naming no pytest run, and a run that
  doesn't load a kit answer as before. `moxi.terminal` exports the name as
  `TEST_RUN_PID_ENV`, and `Run` gains `test_run_pid` and `test_run_pid_now`.
- `moxi.proc.run` takes three options that name a run and end all of it, each off unless
  given, so every existing call behaves as before. `tag` puts a string in the command's
  environment as `MOXI_RUN_TAG` (the new constant `moxi.proc.RUN_TAG_ENV`), so every
  process that inherits the environment carries it, one that left the process group
  included. `on_start` is called with the first process as a `ProcId` once it has started
  (on Windows, once it is in its job); one that raises ends the run and is raised.
  `end_leftovers=True` ends everything the run started before `run` returns or raises:
  on a normal end, a timeout and an interrupt, the process group and every process
  carrying the tag get `first_signal`, then `grace_s`, then SIGKILL, and a second
  interrupt during the grace kills at once. On Windows the run's job is made
  kill-on-close, so the tree also ends when the caller dies, and it is terminated on
  every end. A caller that passes them needs `moxi>=0.1.12`.
- The ending of a set of processes is one piece of code, shared by the watchdog of
  `spawn(..., lifeline="watch")` and `run`'s `end_leftovers`.
- `moxi.proc.run` writes a str on stdin as UTF-8 and keeps the newlines in that str.
  On Windows the text-mode pipe had turned each `\n` into `\r\n`.
- Two core settings say how Moxi shows a time: `time.zone` (an IANA name, or `machine`)
  and `time.clock` (`12-hour`, `24-hour` or `machine`), both `machine` by default and
  shown first in Settings > core. `machine` is read from the machine's own settings, not
  the process's environment: on Linux `/etc/localtime` and the locale files, on macOS
  `/etc/localtime` and the global preferences, on Windows the registry, with CLDR's
  Windows zone map and hour-cycle regions kept in the core (`moxi._cldr`, written by
  `tools/cldr.py` from a CLDR release and a tz release). The map gives IANA's own name
  for each Windows zone (`Asia/Kolkata`, not CLDR's `Asia/Calcutta`), so it loads on a
  system whose tz database leaves out the old names' links, and keeps the zone's other
  names to try where that name doesn't load. The core depends on `tzdata` on Windows
  only.
- New `moxi.times`, the formatter every time Moxi shows a person goes through: `clock`,
  `near`, `moment`, `day` and `date`, with `show_seconds` and `say_today`, built from one
  set of fields in the zone with English month and weekday names and ISO dates in both
  clocks; `time_of_day` and `parse_time_of_day` for a schedule's time of day; `read()`
  for the zone and clock in use and where each came from; `zone()` for cutting days. The
  zone and clock are resolved at each call, so a long-running process follows a change.
  `tests/time_cases.json` holds the cases it is tested against.
- `moxi.times.duration(length_s)` or `duration(start=, end=)` shows a length of time the
  same in every zone and clock, each length cut down to the unit shown: `0m` for zero or
  less, `<1m`, `14m`, `3h 05m` (minutes kept below ten hours), `13h`, `2d 4h` (hours
  kept below ten days), `12d`.
- `moxi.times.read_local` and `read_day` read back what the formatter prints, in either
  clock, so a time a command shows pastes back into one that takes a time: a `moment`,
  `near` or `clock` text, ISO 8601 (a zone-less one in the zone) and epoch seconds; a
  day as `2026-11-08`, `Nov 5` or `today`. A text with no year reads in the year that
  puts it nearest now across the year's end; a weekday with no date is refused.
- `moxi.times.near` and `date` take `words`, for a line or a page that words a day:
  `yesterday 21:34`, `tomorrow 00:10`, and `Wed 23:58` for another day within six days
  either side of today; `date` gives `today`, `yesterday`, `tomorrow` or `Wed`. Further
  off, each is the form as it is without `words`. A caller that starts a sentence with
  one capitalises it. `read_local` reads `yesterday` and `tomorrow` with a time, and
  `read_day` reads `yesterday` and `tomorrow`, in any case; a bare weekday is refused by
  both, with the fix to give the date. `tests/time_cases.json` gains the cases, which
  ui's page formatter is held to as well.
- `moxi config set moxi time.zone` refuses a zone the zone database doesn't know and
  leaves the file as it was: the core has a `CONFIG_CHECK` of its own,
  `moxi.times.check_config`, which `moxi config moxi check` runs too (both take a
  module's check from `moxi.config._check_target`). A file edited by hand to a bad zone
  still reads: times fall back to the machine's zone and the doctor's new `time` row
  fails, naming the key, the value and the fix. A bad key elsewhere in the file leaves
  the time settings in use. The row says which zone and clock times
  are shown in and where each came from, and warns on a fixed-offset fallback, an
  ignored `TZ`, or a macOS clock forced against its locale.
- The core's own shown times follow the time settings: `moxi doctor`'s unit "since",
  a timer's last run and a held record's time, `moxi config <module>`'s "last set at",
  and the settle text's schedule times (`time_of_day`), which add "machine time" when
  times are shown in another zone (`moxi.times.in_machine_zone`). The README gains a
  "Times" section.
- A `TZ` in the `moxi` console script's own environment sets that run's zone
  (`moxi.times.use_run_zone`): `TZ=UTC moxi ...` prints its times in UTC. A value the
  zone database can't load is ignored. No other process reads `TZ` for shown times.
- The catalogue lists fleet, the fleet lead, marked `unreleased`. Its version is 8.


- `moxi.paths.link_target(path)`: the target a link or junction holds, spelled as the
  system spells a path. On Windows `os.readlink` gives an absolute target as
  `\\?\C:\...`, so the placer read every one-file link it had made as "the source
  moved" and replaced it on every run, wherever the account can make symlinks (Developer
  Mode, an administrator, CI). The placer and `moxi uninstall` read a link's target
  through it.
- `moxi.paths.__all__` lists `link_target` and `uname`, which other modules call.
- On Windows `moxi run` hands the command the gate's stdin, stdout and stderr when they
  are a file or a pipe, and a gate run from a terminal shares its console with the
  command. The command started with no window of its own, so it read and wrote a hidden
  console, and a supervisor's log or a caller's pipe got nothing.
- `moxi.files.replace(src, dst)`: `os.replace`, which on Windows is tried again for up to
  a second while another process holds the target open without delete sharing (a
  reader, a virus scanner, another write of the same file). It is the replace
  `atomic_write` and the record log's roll already used, now public so a module that
  writes through a temp file of its own uses the same one.
- `moxi.files.writable(path)`: whether this account can write a file or folder. On
  Windows `os.access` reads only the read-only attribute, so a folder its access list
  closes read as writable; there it tries a write. The doctor's record row reads a
  record's folder through it.
- On Windows a watched `proc.spawn` whose Job Object can't be made kills the child it
  started suspended and raises, where the child was left suspended for good.
- On Windows `files.append_record` raises an error from the byte lock it holds while it
  writes other than another holder's, where it retried it every 2 ms for ever.
- On Windows `proc.run`, a watched `proc.spawn` and `moxi run` start the child suspended
  and let it run only once it is in its Job Object. It was put there just after it
  started, so a child that started a process of its own at once (Git for Windows'
  `bash.exe` starts its real program that way) could leave that one outside the job, and
  a timeout, a closed lifeline or the gate's end left it running.
- `moxi.paths.uname()`: `platform.uname()`, read on Windows without a WMI query, and the
  core's host name and its requirement markers read `platform` through it. CPython 3.12
  asks WMI on a thread of its own and gives the query up after a fraction of a second,
  as it does wherever WMI is slow to answer the account; the thread then closes whatever
  handle it reads from the caller's gone stack frame, so a Moxi process on Windows could
  die with an access violation or have a file, pipe or socket closed under it seconds
  later. With the query refused, `platform` answers from its own fallback.
- On Windows `moxi install` and `moxi uninstall` work in the environment the running
  `moxi` lives in. Windows refuses to remove or write over a running executable, and uv's
  re-run of the `moxi` tool removes and writes its executables again, so the install
  failed and uv then tried to delete the whole tool environment. While the command runs,
  each `moxi` executable is renamed to `<name>.old-<hex>` with a copy left in its place;
  the renamed file is removed afterwards, or by the next install or uninstall when it was
  still running.
- On Windows a closed `proc.lifeline` wakes a main thread asleep in `time.sleep`, so the
  default close raises `KeyboardInterrupt` there as on POSIX. It interrupted through
  `_thread.interrupt_main`, which never wakes a sleep on Windows, and the process was
  ended at the five-second grace instead.
- On Windows `files.append_record` holds a byte of the log far past its end while it
  writes. The C runtime's append mode there is a seek to the end and then a write, so two
  processes appending at once could write at one offset and one line overwrote the other.
- `moxi.ipc.address(module, name, env)` and `moxi.paths.socket_path(module, name, env)`
  take an optional environment: the address a server started with that environment
  serves at, read from it alone. A caller holding another process's environment (a
  session hook given the session's) could only build the POSIX path by hand, which on
  Windows names no pipe and on POSIX misses the short path a long runtime folder gets.
- On Windows `moxi.render.install()` reads the user's known folders before it adds the
  hook, and `moxi._win.known_folder` gives those answers from then on. A render could not
  name a module's folders on Windows, because the shell is asked through `ctypes`, which
  the hook refuses, so a status line render there showed only `config?`.
- `moxi.proc.run` takes `end_tree`: with it, whatever the child left running is ended once
  it exits, not only on timeout (POSIX: SIGKILL to its process group; Windows: the job
  the run already puts it in is terminated), so nothing a command started outlives it.
- On Windows a child `spawn(..., detached=True)` starts appends to `output` instead of
  writing over it from the start. The C runtime's append mode is its own and doesn't reach
  the handle a child gets, so the file is now opened at its end.
- On Windows a `moxi.ipc` pipe is named for the module's runtime folder as well as the
  user: `\\.\pipe\moxi-<module>-<name>-<user>-<home>`, `<home>` a hash of the folder's
  real path, case-folded. Two Moxi homes under one account no longer share a daemon's
  pipe, and two spellings of one home (a short 8.3 name, another case, a junction)
  still do. A client and a server of different versions don't meet across this change.
- `moxi.ipc.lock_path(address)` is public: the lock file a server holds while it serves
  `address`, beside a Unix socket, and for a Windows pipe in the module's runtime folder.
- The start mark names a module run with an option before `-m` (`python -X <option> -m
  <module>`, or `-W`) as `python -m <module>`, as it names one run without the option. It
  named the script's file.
- `moxi.units.register_task(key, command, at=, mark=, cwd=, limit_minutes=)` and
  `remove_task(key, mark=)` register and remove one command's timer task on Windows, for
  a timer no module declares: the task `\<key>-<SID>` in the library's root, one per
  account, running as this account (`InteractiveToken`, `LeastPrivilege`) at `Priority`
  4, the normal priority class, with daily calendar triggers at local times, `IgnoreNew`,
  no catch-up and no wake, and the given time limit. `register_task` reads the earlier
  task, registers from a temporary UTF-16 file, reads the task back and checks its mark,
  times, priority and limit; on a failure it puts the earlier task back (or deletes the
  new one) and raises `OSError` with `schtasks`' text, and it returns `Registered(task,
  earlier_mark)`. `remove_task` ends and deletes the task only when its mark is the one
  given. Both raise `NotImplementedError` off Task Scheduler. Pipe bytes that are not
  UTF-8 are read in the machine's OEM code page, which is what `schtasks` writes through
  a pipe, so a mark or path with non-ASCII characters reads back as written. Its XML is
  written by the same code as a declared unit's, whose XML is unchanged, and the fence
  gains one read,
  `schtasks /query /tn <task> /xml`.
- `moxi._win.Job` takes `name=`, made under that name so another process can open it,
  and raises `FileExistsError` for a name a job already has. `Job.start(args,
  **popen_kwargs)` starts a process suspended, puts it in the job and only then resumes
  it, so nothing it starts runs outside the job; a start it can't place is ended before
  it ran and raises `OSError`. `Job.cpu_s()` is the user plus kernel time of every
  process the job has held. `job_cpu_s(name)` reads that from a process inside a named
  job, and `is_below_normal()` says whether this process runs below the normal priority
  class.
- `moxi.files.replace(src, dst)`, the replace `atomic_write` uses, is public: on Windows
  it tries a refused replace again for up to a second; elsewhere it is `os.replace`.

- `moxi.place.move_aside(path, harness=...)` moves a path no placement holds under the
  core's `displaced/<stamp>/<harness>/`, the way a replace moves an occupant aside (one
  rename, or a checked copy across volumes), and returns where it went.
  `moxi.place.placed_targets()` gives every target any owner's placement holds.
- `moxi config set MODULE KEY` and `unset` refuse with exit 3, writing nothing, when the
  key is the switch of one of the module's timers, the change would turn it on, and an
  agent's session started the run (`moxi.terminal.agent()`). Turning one off is never
  refused. `moxi.units` gains `switched_timers(module, key)`, `timer_turned_on(module,
  key, op, value)` and the refusal's words, `TIMER_ON_REFUSED`.
- The skill placer (`moxi.place.apply`) compares an occupant with what it would place
  before a replace moves it aside: a file by its bytes, a folder by its files' names and
  bytes, a link by where it points. Equal, it replaces with no question. Different, it
  replaces only with `accept_diff=True` or when `ask`, a new yes-or-no callback for a run
  at a terminal, answers yes to a question naming what differs; otherwise it refuses
  that occupant, naming `--accept-diff`. `moxi install` gains `--accept-diff` and asks at
  a terminal. A caller that passed `replace=True` and wants today's replace of any
  occupant passes `accept_diff=True` too; it needs `moxi>=0.1.11`.
- A replace moves the occupant with one rename. Across volumes or filesystems it copies
  it whole, checks the copy by hash, then removes the original; any other failure (a
  file Windows holds locked) fails the move and places nothing. When placing after the
  move fails, the placer removes what it wrote and moves the occupant back, and a move
  back that fails names where the occupant is kept. A copy across volumes whose removal
  of the original fails partway raises `moxi.place.PartlyMoved` (an `OSError` with
  `path` and `copy`), whose words say what is left at the path may be only part of it
  and where the whole copy is; the placer's line says so too.
- New `moxi.terminal.agent(view=None, run=None)`: the agent test. It names the harness
  (`claude`, `codex` or `opencode`) whose session started the run, or None, by the
  terminal walk's agent signs: a harness's program above the run, Claude Code's or Codex's
  Linux sandbox, or Claude Code's tool mark. Unlike the walk it climbs past a Moxi
  program, a unit and the start mark, so a session a Moxi launcher started is still an
  agent's. Where the walk can't go on, it names none. A module needs `moxi>=0.1.11`.
- New `moxi.terminal.person(stdin=None, stdout=None, view=None, run=None)`: whether a run
  is at a person's own terminal, with terminals on both standard streams, no agent
  harness above it, and a process walk that can place it and finds nothing Moxi or an
  agent started above it. On Windows, Git Bash's mintty pty pipes count as the terminal
  sides of standard input and output.
- `moxi config` reaches a table a module keeps in a file of its own. A module names it in
  its announcement's new `CONFIG_TABLES` (`{name: "package.module:NAME"}`; `moxi modules
  --json` lists it as `config_tables`), and the hook it names lists the table's rows and
  changes one. `moxi config <module> show` and `show --json` list the rows after the
  module's own keys as `<table>.<row>`, with `table_title`, `table_line`, `table_file` and
  `applies`, and `warning`, `refused` and `clear_only` where the module gives them. `moxi
  config set` and `unset` of a row call the hook, with the same exit codes, `--json`
  answer and history line as a config key, and print the module's warning lines after
  their own (on stderr as `warning: <line>` with `--json`, so stdout stays one object).
  `--add` and `--remove` on a row are refused. When the table's file can't be read,
  `show --json` gives one item with `table_error` and `table_fix` in place of the rows
  and exits 1; when the module's config file can't be read, its error object gains
  `keys`, the tables' rows, which `set` still writes. A table named like a top-level key
  of the module's own schema is refused when `moxi config` reads the tables. A module
  with no `CONFIG_TABLES` shows exactly what it showed before.
- New `moxi install <module> --setup-only`: runs an installed module's `SETUP` again in a
  fresh process under the core lock and records the version it ran at in `setup.json`,
  as an install's settle step does, and nothing else: no install, no index, no catalogue
  gate, no home move, units, skills, questions or listeners. It works on a module the
  catalogue marks unreleased, or one another tool installed. A module not installed here
  is refused (exit 3); one that declares no `SETUP` is said and nothing is recorded; a
  `SETUP` that fails exits 1 and leaves the record as it was. It takes no other option.
- The doctor's `setup version` row names `moxi install <module> --setup-only` as its
  fix, in place of `moxi install <module>`, which refuses a module not on PyPI. A module
  that declares no `SETUP` no longer gets the row: it has no setup to run again.
- The terminal walk's docstring names the person neutrally, never "his".
- A `moxi.ipc` Unix server closed within a second of an accept failing at the
  file-descriptor limit no longer logs errors after close: `close()` cancels the accept
  retries asyncio still holds for its listener, each of which logged
  `Invalid file descriptor: -1` with a traceback when it ran on the closed socket.
- `moxi.proc.run` takes `first_signal` and `grace_s`: on POSIX a timed-out run sends its
  group that signal first (`"SIGINT"`, which test runners stop cleanly on) and waits
  `grace_s` seconds before the SIGKILL. The defaults, SIGTERM and `KILL_GRACE`, are
  unchanged. A module that passes them needs `moxi>=0.1.11`.
- On Windows `moxi doctor --costs` shows a module's daemons' open handles in a row of its
  own, `cost handles`, as `N open handles`, and never compares them with the module's
  `fds` budget, a POSIX fd limit: a handle count also holds events, threads and registry
  keys, so the doctor no longer warns `232 open files, over its budget 64` with nothing
  wrong. A Windows `Measure` has `handles` and `fds` None; elsewhere `handles` is None
  and `fds` and its warning are unchanged.
- On Windows, removing a unit (`moxi uninstall`, or a unit a module no longer declares)
  ends its task and waits, up to 5 s, until the task no longer reads `Running` before it
  deletes it, so the uninstall's package step no longer meets the daemon still holding
  its `.exe` shim (os error 32). A task still running at 5 s is deleted anyway, with a
  line saying so. When the task's state can't be read (no PowerShell, or a read that
  fails, as over ssh), it is deleted without the wait, with a line saying why.
- `moxi.proc.exec_env(lifeline_fd, env=None)` gives a process about to exec into a
  program the `"fd"` lifeline `spawn` gives a child it starts: it makes the pipe's read
  end inheritable and returns the environment with `MOXI_LIFELINE_FD` naming it, so the
  program's `lifeline()` stops it when the process holding the write end closes it or
  dies. POSIX only; on Windows it raises `OSError`. A module that calls it needs
  `moxi>=0.1.11`.
- New `moxi.modules.announced(name)`: what `load` finds for a module (its distribution,
  its entry point, its announcement imported and checked) without importing its `API`
  module. It shares `load`'s record and never raises; an absent or broken module's record
  says so, with `segment` None.
- The `SEGMENT` field says how a segment is called: `segment(session_id, now=None)`, or
  `from_input(payload, now)` when the module defines it, given Claude's status line input
  as parsed JSON. Each returns an object with `text` and `coloured()`, or None.
- New `moxi.render`, the render audit hook, moved here from moxi-cache unchanged:
  `install()`, `installed()`, `Refused` and `load_segment(name)`. A process that renders a
  status line segment installs it first, and can then read and do nothing else.
  Importing it loads no `urllib.parse`; only the check of a `sqlite3.connect`
  URI does.
- The catalogue lists statusline, the Claude Code status line, marked `unreleased`.
  Its version is 7.
- New `moxi.config.set_many(module, changes, by=, base=)`: several keys set in one write,
  checked once as a whole, so keys bound to each other move together; any refusal writes
  nothing. New `moxi.config.draft_text(module, changes, base=)`: the text `set_many`
  would write, byte for byte, and the stamp of the file it was built over, with no lock
  and no write. Given that stamp as `base`, either refuses with the new `ConfigChanged`
  (exit code 75) once the file has changed.
- New `moxi.paths.claude_home(env=None)`: Claude Code's folder, `$CLAUDE_CONFIG_DIR`
  else `~/.claude`, read from the given environment alone. A leading `~` in the variable
  is that environment's home folder.
- The skill placer finds Claude's built-in skills and agents folders through
  `claude_home`. What it places doesn't change.
- New `moxi.harnessfile`, the writer for a harness's own files (Claude Code's
  `settings.json` and the like), moved here from moxi-loadout so every module that writes
  one shares one rule: `Doc` reads a file once, keeping a JSON file's key order and
  indent; `write(doc, backups, keep)` drops the write when the file changed since it was
  read, keeps the old bytes under `backups`, writes atomically in the file's own mode and
  through a link, and leaves no lock file. Its refusal lines name no module. With
  `keep_copy`, the write first hands the bytes it is about to replace to the caller, and
  writes nothing when that raises `OSError`.
- A `moxi.ipc` Unix server at the file-descriptor limit logs a failed accept once a minute
  per errno, as one `moxi.ipc` warning naming the socket, with a count of the failures
  held back since the last line, in place of asyncio's traceback for each failure (up to
  101 per readiness event). `serve` puts a filter in front of the loop's exception handler
  to do it; every other context reaches that handler as before.
- A retired key may carry `left_out = true`, for a key in a file every process of the
  module reads, where one stale line would stop them all. A file that still sets such a
  key reads as though it didn't: the `Settings` list it in `left_out`, by name with its
  `retired` words, in place of a `ConfigError`. `moxi config check` passes and warns,
  naming the key and its `retired` words; `moxi config set` still refuses the key, and
  `moxi config unset` removes its line from the file. A module that marks a key `left_out` needs `moxi>=0.1.11`: an older core refuses its
  schema for the unknown field.


- `moxi.doctor.Row` gains `needs`, given by keyword: on an `off` row given because a
  module or an extra is not installed, it names that part, a module (`projects`) or
  `<module>[<extra>]` (`ui[gateway]`). `Row` refuses it on a row that is not `off`, and a
  value in neither form; `moxi.doctor.is_needs_value` says whether a value is in the form.
  A module that sets it needs `moxi>=0.1.10`: an older `Row` refuses the keyword.
- `moxi doctor --json` writes `needs` on a row that carries it and leaves the key out of
  every other row. The plain report is unchanged.
- A daemon's `HEALTH` row keeps the `needs` of the row its target returned.
- An extension's `off` row, an optional link to a module that is not installed, needs that
  module.
- The catalogue gains `memory` (`moxi-memory`), marked unreleased, so `moxi install memory`
  and `moxi modules --available` know it by name. Its version is 6.


- A settings key may carry page fields, which say how a settings page shows it: `label`,
  `line`, `common`, `group`, `unit`, `choices`, `pick`, `hurts`, `terminal` and
  `elsewhere`. They change nothing a key is or how it is read. The schema reader checks
  each, refuses them on a retired key, and refuses a schema that marks more than seven
  keys `common`. A module that fills them needs `moxi>=0.1.9`: an older core refuses its
  schema for the unknown fields. `moxi.config` names them in `PAGE_FIELDS` and the cap in
  `COMMON_MAX`; `moxi.config.Key` takes them by keyword only.
- `moxi config <module> show --json` carries each key's page fields: strings or null,
  `common` and `pick` as bools, `choices` as `{value, words}` rows in the enum's order,
  `hurts` and `terminal` as tables or null.
- `moxi config set` and `moxi config unset` take `--json`: the command prints one object,
  `{changed, problem, fix, units}`, and nothing else on stdout, with a refusal's problem
  and fix apart and the lines applying the module's units said in `units`. The exit codes
  are unchanged. `problem` is the bare predicate (`is not a setting of demo`) when the
  refusal is about the value of the key being set, and otherwise the whole sentence naming
  what it is about: the config file (locked, not valid TOML), another key in it, the
  module, or the module's settings schema.
- A change refused because the module's settings schema cannot be read raises the
  schema's own `SchemaError`, naming the key at fault, in place of a `ConfigError` that
  named only the schema's file. The exit code is still 3.
- The core's own keys carry their page fields.


- `moxi.proc.run` takes `output`, a file path: the child's stdout and stderr both go
  straight to that file, created 0600 or appended to, so a long run's output is not held
  in memory.
- Public names renamed for the naming rules (callers passing the old keyword or reading
  the old name must change): `moxi.config`: `set` is now `set_value`; `moxi.place`:
  `FOLDER_NOTE` is now `DIR_NOTE`; `moxi.place.Harness`: `folder` is now `harness_dir`.
- Doctor CPU samples now store `cpu_s`. Samples with the older `cpu_seconds` field are
  not read.
- The catalogue gains `rounds` (`moxi-rounds`), so `moxi install rounds` and `moxi
  modules --available` know it by name. Its version is 3.
- `moxi modules --available --refresh` fetches the catalogue a released core shipped,
  not main's: it lists the `moxi-v<version>` tags and, from the highest down, at most
  three, takes the first whose version PyPI has. No released version keeps the shipped
  copy, as a missing file did. `moxi.catalogue.URL` is gone; `TAGS_URL`, `INDEX_URL`
  and `FILE_URL` name the three reads.
- A catalogue entry may say `unreleased = true`; `moxi install NAME` then refuses with
  "not on PyPI yet; install it from a checkout with --from" unless `--from` gives its
  source. `moxi.catalogue.Entry` gains `unreleased`.
- Every catalogue entry says `unreleased = true`, since no module has a released version
  yet; a core release after a module's first release drops its mark. The catalogue's
  version is 5.
- The terminal record's set holds `OPENCODE_CONFIG_DIR`, so a page check can compare
  OpenCode's home.

## 0.1.7 (2026-11-08)

- Public names renamed for the naming rules (callers passing the old keyword or reading
  the old name must change): `moxi.cli.shortcut_text`: `windows` is now `is_windows`;
  `moxi.config.Key`: `type` is now `value_type`; `moxi.files`: `CLAIM_VARIABLE` is now
  `LOCK_FD_ENV`; `moxi.files.edit_toml`: `timeout` is now `timeout_s`;
  `moxi.files.lock`: `timeout` is now `timeout_s`; `moxi.ipc.Client`: `timeout` is now
  `timeout_s`; `moxi.ipc.Client.call`: `timeout` is now `timeout_s`; `moxi.ipc.connect`:
  `timeout` is now `timeout_s`; `moxi.ipc.serve`: `write_deadline` is now
  `write_timeout_s`; `moxi.ipc.Server`: `write_deadline` is now `write_timeout_s`;
  `moxi.names`: `is_skill_folder` is now `is_skill_dir`; `moxi.paths`: `ANCHOR_HOME` is
  now `ANCHOR_HOME_ENV`; `moxi.paths`: `DEVICE` is now `DEVICE_ENV`; `moxi.paths`:
  `HOME` is now `HOME_ENV`; `moxi.place`: `folders` is now `harness_dirs`;
  `moxi.place.plan`: `git_seconds` is now `git_s`; `moxi.proc`: `environ` is now
  `process_env`; `moxi.proc.run`: `input` is now `stdin_data`; `moxi.proc.run`:
  `timeout` is now `timeout_s`; `moxi.store.connect`: `timeout` is now `timeout_s`;
  `moxi.terminal`: `MARK` is now `STARTED_BY_ENV`; `moxi.terminal.read`: `retry` is now
  `retry_s`; `moxi.units.stop`: `record` is now `stopped`.
- The catalogue lists all sixteen first-party modules, so `moxi install <module>` and
  `moxi modules --available` know each by name. Its version is 2.
- The README says what the core needs (psutil, and its own copies of tomlkit and
  packaging), that macOS and Windows are untested, every command `moxi help` lists, and
  where `moxi install` writes outside Moxi's own folders: skills and agent files for
  Claude Code and Codex, and a module's daemons and timers. It points to the
  repository's list of packages instead of keeping its own, and installs from PyPI.

## 0.1.6 (2026-11-07)

Not published.

- Unit names carry the home. With `MOXI_HOME` set, units are named
  `moxi-<tag>-<module>-<name>` (systemd), `moxi.<tag>.<module>.<name>` (launchd) and
  `\Moxi\<tag>\<module>-<name>` (Task Scheduler), and run with that `MOXI_HOME`. The
  default home's names are unchanged.
- New `moxi.units.home_tag()`, `moxi.units.environment(module)` and
  `moxi.units.ids(module, name, kind="daemon")`. `ids` returns `()` with no supervisor,
  and on a supervisor this moxi has no writer for.
- `moxi run` takes `--home PATH`.
- The terminal check reads a tagged home's unit names too, and names the module that
  started the terminal, not the home's tag.
- `moxi install` refuses a module's units, cause `locator`, while the shell sets one of
  that module's own locators (`MOXI_<M>_HOME` and the rest); use `MOXI_HOME` for a
  second store.
- `moxi install`, and every other caller of the unit plan, refuses a daemon's socket
  address when another Moxi home's socket file names it, or when something other than
  this home's own daemon listens on it. The refusal names what holds it and the setting
  to change. A home re-installed while its own daemon runs is never refused for its
  port. To tell whose listener holds an address, the plan makes one supervisor status
  read, and a short TCP connect when its own socket doesn't hold it. Each address is
  judged by the socket unit that names it, so a home whose `::1` socket unit is down
  while its `127.0.0.1` one listens is still not refused for `127.0.0.1`.
- One-time cleanup: a unit an earlier `MOXI_HOME` install wrote has the default home's
  name, and only its owner can tell it apart, so disable and remove it by hand.
- `place.Item` gains `volatile`: paths inside a copied folder that the copy's and the
  source's hashes leave out, so an owner may write into a placed copy. The mark records
  them.
- A copied folder the placer makes is writable by its owner, so a copy of a read-only
  install can be written into and removed.
- The settle's skills step leaves every placement made with `dest` to whoever made it:
  a copy a module's `SETUP` places survives that module's settle and every later one.
- `test` is a name the core keeps for itself, since `MOXI_TEST_` is moxi-dev's test-tier
  prefix. New `names.reserved_why(name)`; `moxi install` and `modules.load` say why a
  kept name is refused.
- New `modules.setup_ran(module)`: whether the core records that the module's `SETUP`
  has run in this home.
- The fake units backend, a test helper, is no longer part of the installed package
  (`moxi.units._fake` is gone); it lives in the core's tests.

## 0.1.5 (2026-11-07)

Not published.

- `units.status` and the five acts take `kinds`, a mapping of a foreign unit to
  `"daemon"` or `"timer"`. Only Task Scheduler reads it: a foreign task read as a
  daemon is active only while it runs, failed when its last result is outside Task
  Scheduler's success band, and its acts wait for the task's state around `/run` and
  `/end`. With no kinds every row and act is as before.
- New `units.TASK_STATUS_CODES`, Task Scheduler's success band (0x41300-0x413FF).

## 0.1.4 (2026-11-07)

Not published.

- New `moxi.terminal`: the `moxi` command records the terminal's environment and its launch
  chain, and the doctor reports that record in its terminal row. The check that compares
  a page's environment with the record lives in ui.
- The Windows folders come from the shell through ctypes; the core no longer needs
  platformdirs.

## 0.1.3 (2026-11-04)

Not published; summarised from the repository's history.

- `files.append_record` takes `refuse`, a set of field names a record may not hold at
  any depth, and `collapse`, which writes the first rows of a busy class and counts the
  rest, so a log facing unauthenticated callers stays bounded without losing a row
  silently. Both are off by default.

## 0.1.2 (2026-11-03)

Not published; summarised from the repository's history. Moxi's packages moved into one
repository, `CodeManEthan/moxi`, and the core grew the foundation the modules share.

- Python 3.12 or later.
- Only the core provides the `moxi` command; a module installed on its own brings none.
- New commands: `moxi uninstall` (with `--purge`), `moxi paths`, `moxi doctor`,
  `moxi help`, `moxi version`, `moxi modules --available [--refresh]`, and `moxi config
  set` and `unset`.
- The catalogue of first-party modules: `moxi install` refuses a name it doesn't list
  unless given `--third-party` or `--from`.
- The announcement, a module's one declaration of itself, read in schemas 1 and 2.
  Among what it may declare: daemons and timers, which the core writes as systemd user
  units, launchd agents or Task Scheduler tasks; socket daemons, started at login or at
  the first connection (schema 2 lets that follow a bool setting); skills and agent
  files, which the core places for Claude Code and Codex; and doctor checks.
- New modules for module code: `moxi.files` (atomic writes, locks, records, with
  `append_record` able to write durably and without a size cap), `moxi.proc`,
  `moxi.aio`, `moxi.ipc` (a newline JSON-RPC wire over Unix sockets), `moxi.units`,
  `moxi.place`, `moxi.doctor` and `moxi.log`.
- `MOXI_HOME` puts every module's files under one directory.
- The config reader keeps comments when it writes, through a vendored copy of tomlkit.
- The module contract check moved to the contributor tools, `moxi-dev`; `moxi check` is
  gone.

## 0.1.1 (2026-10-22)

- Comments and docstrings state each rule in plain words.
- The source distribution lists the paths it includes instead of the ones it leaves out.

## 0.1.0 (2026-10-21)

The first public release.

- The `moxi` command: `moxi modules`, `moxi install <module>` with its optional extras,
  `moxi shortcut <module>`, `moxi config <module>` and `moxi check`, which checks a
  module repository against the module contract.
- Names, paths, one config file per module, and module discovery through the
  `moxi.modules` entry point.
- Python 3.11 or later.
