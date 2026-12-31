# Moxi

Moxi is a harness for running many AI coding-agent sessions as one system. Popular agent
CLIs such as Claude Code and Codex add little structure around a session. Moxi adds some,
and it makes opinionated choices to do it: agents have names and identities, sessions
message each other, and a clock tracks when a session's prompt cache goes cold. These
choices won't suit everyone.

Moxi is built as modules that plug together. A module installs with the modules it
requires and nothing more; the rest are optional, and a feature that needs a missing
module is off and quiet.

## Modules

This package is the core: names, paths, one config file per module, module discovery,
the GitHub repository a git remote names (`moxi.github`), and the `moxi` command. Every other module is its own package, installed with
`moxi install <module>`. The repository's README lists every package with its PyPI name
and what it does:
[github.com/CodeManEthan/moxi](https://github.com/CodeManEthan/moxi#packages).
`moxi modules --available` prints the same list of modules from the command line.

Every module's code is a folder under `packages/` in one repository,
[CodeManEthan/moxi](https://github.com/CodeManEthan/moxi), and its issues go to that
repository's tracker: [CodeManEthan/moxi/issues](https://github.com/CodeManEthan/moxi/issues).

### A module's announcement

A module announces itself to the core in a small module of its own (`moxi.modules` lists
the names it may define). `ANNOUNCES` is the announcement schema it is written to. A key
that came with a raised schema is refused, and the module is broken, while the module
announces less. A core that reads up to an older schema than a module announces refuses
the whole module, with the reason to upgrade moxi, since the rest of its announcement may
use keys that core does not know. So a release of a module whose `ANNOUNCES` rose raises
its floor on the core to the release that reads that schema.

A unit's declaration, an entry of `DAEMONS` or `TIMERS`, takes these keys:

- both: `command`, `args`, `doc` (the unit's own line, which its unit file carries),
  `platforms`, `switch`, and `stop` (a timer's from schema 3);
- a daemon's: `upgrade`, `memory_high`, `memory_swap_max`, `socket`, `slice` (schema 4)
  and `stop_command` (schema 5);
- a timer's: `every` or `at`, and `days`;
- the words a person reads, from schema 6, each one line: `title` (at most 40
  characters), `purpose` (one sentence, at most 160) and, a daemon's only, `needed_by`
  (what stops working without it, at most 160). No unit file and no declaration digest
  holds them, so adding or changing one rewrites no unit and ends no approval.

A run-time declaration (`UNITS_FROM`) may also give `argv` in place of `command`, `cwd`
and `enabled`, and a timer there may have no `switch`.

An announcement can give optional text about the module.

- `SHORT_SUMMARY`: a few words that read on from the module's name, such as
  `git hooks and one shared committer` for repo; at most 48 characters, with no full
  stop. The core holds it to one non-empty line and to no length.
- `START_LINE` is one line of up to 300 characters that tells an agent when to reach for
  the package, without the package's name in front. Use `row` when the package's `start`
  row in turns supplies the line.
- `GUIDE`: a few lines of plain text, the same for every session, that `moxi guide
  <module>` prints: how to do the common thing, what needs the person, and where the rest
  is. moxi-dev's contract check holds it to 12 lines and 1,200 characters and asks one of
  every module with a `START_LINE`; the core refuses only a value that isn't text with
  something in it, so a longer guide in a module of your own still prints.
- `SHOWN_ON`: for a module with no page of its own, the modules whose pages show its
  work, each with the words read before that page's title, such as
  `{"repo": "its snapshot shows"}` (read as "its snapshot shows on Git hooks"). Each key
  is spelled as a module's name and each value is one non-empty line; whether the named
  module is installed, or known, is the reader's to look at.

An older core ignores any of these names it doesn't know, so a module of any schema may
give them. Only a new key inside a `DAEMONS`, `TIMERS` or
`STORES` entry comes with a raised schema.

## What it needs

- Linux. The core also has macOS and Windows code (launchd and Task Scheduler for
  daemons, the Windows folders and consoles), and the repository's CI runs its tests on
  both. Those runs gate each release, and will gate each landing too, but nobody runs
  Moxi there yet: treat macOS and Windows as untested.
- Python 3.12 or later, and [uv](https://docs.astral.sh/uv/), which `moxi install` uses
  to add modules.
- One third-party package, psutil. The core also carries copies of two released
  libraries, tomlkit 0.15.2 and packaging 26.3, so it doesn't depend on them.

## Store upgrades from a checkout

An installed Moxi may upgrade its stores. Code loaded from a checkout may upgrade stores
that checkout made, but it refuses a pending schema upgrade of an installed Moxi's store,
another checkout's store, or an older store with no owner claim. The refusal changes
nothing and names both ways forward: use or upgrade the Moxi that owns the store, or run
the one command again with `MOXI_CHECKOUT_STORE_UPGRADE=1` to let this code upgrade it.
A copy of Moxi without its `.git`, such as an unpacked archive, can make new stores but
owns none, so it is refused at every later upgrade, also of a store it made, until you
give that answer again.

A refusal that nobody saw, such as a timer's, shows in `moxi doctor` as a failed row of the
module that asked, with the refused command and the variable as its fix. The row goes
once the store no longer needs it: the store is gone, has reached the version that was
wanted or is claimed by the refused checkout, the refused code's folder is gone, or seven
days pass without another refusal. Each store keeps only its last refusal, so when two
checkouts are refused on one store the row names the later. A refusal less often than
weekly, or from a drive that isn't mounted when the doctor runs, may show no row until
its next refusal.
That answer applies only to the command; Moxi removes it before starting agents, hosts or
other children. A module's setup child during `moxi install` is part of the same command
and receives the answer.

## The `moxi` command

Every module runs as `moxi <module> <verb>`, for example `moxi comms send`. The core's own
commands:

- `moxi modules` lists the modules this environment holds, their state and their extras.
  `moxi modules --json` prints the same as one JSON object. In it each module's `starts`
  names, for each daemon that listens on a socket, what starts it now: `login`, or
  `connection` for the first connection to its socket, or `null` when the setting that
  chooses can't be read. It is what systemd and launchd do; on Windows every daemon starts
  at each logon. Python code gets the same value from `moxi.units.starts(found)`.
  `moxi modules --available` lists the first-party modules, installed or not, and
  `--refresh` first fetches the list a released core shipped: the one at the highest
  `moxi-v<version>` tag whose version is on PyPI, since the repository's main branch
  holds unreleased work. It is the one listing command that uses the network (`moxi
  install` and `moxi uninstall` run uv, which does too). A module the list marks
  `unreleased = true` is not on PyPI yet: `moxi install` refuses it unless `--from`
  gives its source.
  In `moxi modules --json` the top-level `short_summary` is the core's own line,
  `the core every module builds on`, and each module's object carries its
  `short_summary`, `start_line`, `guide` and `shown_on` as declared, empty when omitted. A catalogue row's
  `requires` lists the modules it needs outright besides the core (`[]` for none; a row
  without it leaves them unknown). In `moxi modules --available --json` each row's
  `brings` is what installing it here would add beside it, sorted: `requires` followed
  step by step, leaving out each module installed in any state, a broken one too, and
  stopping there. It is `[]` for an installed module, and null when a row on the way
  doesn't say what it requires or the way reaches a module the catalogue doesn't list.
  `moxi modules --choices` lists what your installs left on, what is your own and what is
  off, each with the command that changes it, then the modules you don't have. Name a
  module to see only its lines and the modules it offers. `--json` prints
  `{choices, not_installed}`: each choice has `module`, `state` (`on`, `off` or `yours`),
  `words`, `change` (the command), `key` (its setting, or null) and `new` (whether the
  last install added or changed it), and each module not installed has `name`, `words`
  and `add`. It exits 1 when part of the list can't be read, with the reason on standard
  error, and 3 for a module that isn't installed.
- `moxi install <module>` installs a module with the modules it requires, runs their
  setup, and ends with a list of what is on, what is your own, what is off and what isn't
  installed, with the commands that change each. It asks nothing about switches, timers,
  skills or extras, and does the same whoever runs it:
  - a new module's install choices (its `QUESTIONS`, the switches it names for the
    install) stay off, but for those in its `QUESTIONS_YES`, which a new install turns on;
  - a new timer that has a switch is written off, and a timer whose command or schedule
    changed goes off again, which the install says;
  - a module's skills are placed only with `--skills`;
  - an extra is installed only when `--with` names it, or with `--all` (`--without`
    leaves some out).

  Whatever was set or answered before stays as it is. When you install a module again, its
  setup runs again, no choice changes but a changed timer's, and only what is new or
  changed is listed. A choice whose setting `needs` a module that isn't installed waits
  for that module. A module's own setup may still ask you about something that was yours
  before Moxi; its README says what.
  An install that you stop prints the command that finishes it, with everything you typed.
  One that was killed prints nothing: run `moxi install <module>` again, and it finishes
  the setup of each required module and each installed extra that was left without one.
  Both then print the whole list. When a setup, a unit
  or a skill fails, the list says so on top, with the command to run again, and the exit
  is 1.
  `moxi install <module> --setup-only` runs an installed module's setup again and records
  the version it ran at, installing nothing and reaching no index, so it works for a
  module that isn't on PyPI or was installed by other means. It is the doctor's fix when
  a module's setup last ran at another version. `moxi install <module> --units-only`
  writes an installed module's daemons and timers alone, installing nothing and reaching
  no index, with no setup, skills or questions: the fix `moxi doctor` names for a unit
  that is missing, changed or no longer declared, and, on macOS, for one whose plist is
  current but which launchd has not loaded (`inactive (not loaded)`, after a bootout by
  hand, or a load that failed). That one, and `moxi install <module>` and `--setup-only`
  too, load such a unit from its plist and say so, writing nothing; a unit declared
  `enabled = false`, switched off, or disabled (`moxi services disable`, or a hold) stays
  down. On macOS a unit stopped with `moxi services stop` is not loaded either, so the next
  install loads it again.
  It restarts a daemon only when its own unit changed, so a second run with nothing to
  change writes nothing and says the units are current; it takes `--replace` and no
  other option. Writing a timer that will run turns it on, which is for the person at
  the keyboard: a timer whose switch reads off is written (off) by anyone, while one
  whose switch reads on, or that has no switch, is asked about `[Y/n]` at the keyboard
  (a no leaves a switched timer written off, and a switchless one unwritten). With no
  one at the keyboard, or inside an agent's session, such a timer is left unwritten with
  one line naming the command to run in your own terminal, and a timer whose switch
  other units share waits while that switch reads on. With services installed, the line
  for a timer with no switch also names `moxi services enable <module>/<timer>`, which
  asks your approval and then writes that timer's unit. It exits 1 when a unit failed,
  else 3 when it left a timer for the person, else 0.
  `--set KEY=VALUE` sets one of the module's settings before its setup runs, so setup
  already goes by it: `moxi install memory --set recall.max_points=3`. Give it once per
  setting, and write `--set MODULE:KEY=VALUE` for an extra or a required module that the
  same install sets up. The value is checked as `moxi config set` checks it; one that is
  refused stops that module's setup, and the install exits 1. An install choice you give
  this way counts as answered. A timer's switch is refused, since an install
  turns no timer on for you, and so is a value for a module the install didn't set up:
  each names the command to run instead. When an install stops before a value was set, it
  names the value, and the command it prints to go on gives it again. `--set` also works
  when you run the install again for a module that is already there.
  In a plain environment `moxi install` runs the same from every folder: it reads your
  own uv settings, and a relative `--from` path still starts where you are. An index
  named only in a project's own `pyproject.toml` or `uv.toml` isn't used by `moxi
  install`; name it in your own uv settings, and write a path in them in full.
- `moxi uninstall <module>` runs the module's teardown, then removes its daemons and
  timers, its skills and its package. Its config file is kept, and so are its stores
  unless `--purge` is given (`--yes` answers its questions). In a uv tool environment it
  first checks that it can remove the package: uv on PATH, a uv new enough for the call,
  and uv's record of the `moxi` tool one it can write back. If not, it stops with nothing
  changed and says what to fix. If removing the package fails all the same, the module
  stays installed without its teardown's work, units and skills, and
  `moxi install <module>` sets them up again. The modules it pulled in stay installed:
  each one nothing else holds is named with its own `moxi uninstall` line, so it can go
  later with its own teardown. In a uv tool environment, what is held is what uv's record
  asks for, with its extras, all the way down; a module only an extra nobody asked for
  would bring is not held, so it is written into that record and named. A module that
  another one named requires is held by that one, and named when that one goes. In a
  plain environment only the module's package goes, and the report names in the same way
  each module it requires that no other installed module requires.
- `moxi shortcut <module>` puts a bare `<module>` command on PATH. It is off by default
  and refused when the name is already taken; `--remove` takes it off.
- `moxi config <module>` shows a module's settings and its config file; `moxi config set
  <module> <key> <value>` changes one, keeping the file's comments, and `moxi config unset`
  removes one. A list of tables is written as `[[key]]` tables, and one the file already
  holds that way is changed row by row: a row that stays keeps its comments, and so does
  a row changed where it stands unless a row beside it changed, came in or went too
  (then it is written as a new table); a removed row's comments go with it, but for
  those above the first row's header, which are the array's and stay. One written inline
  stays inline. `moxi config <module> path` prints the file's path, `check` exits
  non-zero when the file can't be read or the module refuses it, and `init` writes the
  file with every key commented out at its default. `moxi config moxi` is the core's own.
  `moxi config <module> show --json` prints every key as JSON, with the page fields its
  schema gives (how a settings page shows the key: its label, its one line, whether it
  shows first, its group, unit, words for an enum's values, and whether a change can hurt
  or is made at the terminal or on another page). `moxi config set --json` and `unset
  --json` print one object, `{changed, problem, fix, units}`, in place of their lines;
  `units` is always there, the lines applying the module's units said (`[]` when there
  are none). A `set` or `config answer` that leaves a timer's switch on while its unit is
  not written yet says so in one more line, `<module>/<timer> is not written yet; moxi
  install <module> --units-only writes it` (for a switch other units share, the commands
  that turn it off, write it and turn it on again), printed after the change, or added
  to `units` under `--json`; the change and its exit are the same.
  A `set`, `unset` or `answer` that would turn a module's timer or daemon on is refused
  (exit 3) unless the run is at a person's own terminal or is the Settings page's write
  for a page signed in there: turning one on is for the person at the keyboard. The
  refusal names `moxi services enable <module>/<name>`, which asks the operator's
  approval, when services is installed and can turn the unit on; else, as for a daemon's
  login switch, it says the operator turns it on at their own terminal. A change a
  module keeps for the operator is judged on every way of writing it (`set`, `--add`,
  `--remove`, `unset`, `answer`, and a table's row): the module's announcement names it in
  `CONFIG_FENCE`, a function given the module's settings as they stand and as the change
  would leave them, which returns what only the operator may do, in words, or None (for a
  table's row, its hook's `person_only` with `preview`, and a `change` that takes `base`).
  At the person's own terminal, or on the Settings page signed in there, such a change is
  made at once. From any other run nothing is written: the operator is asked for exactly
  that change through the launcher's shared approval (exit 75), and once they say yes the
  same command with `--request ID` makes it once, over the file as it was judged; a file
  changed in between is refused and the yes given back. Without the launcher, with no door
  to the operator, or where the fence can't be read, it is refused (exit 3) with the
  command for the operator to run at their own terminal.
- Each key that is one of the module's install choices carries `install` in `show
  --json`: `question` (what it switches, in words), `answered` (somebody chose its
  value), `suggested` (a new install turns it on) and `settled` (it stands as an install
  left it, and nobody has chosen). `moxi config set`, `unset` and `answer` count as
  choosing, also where the value stays the same, and so do `--set` and a value written
  into the config file by hand. A timer's switch that an install sets off is settled
  again, whoever had chosen. `show` itself records nothing. `moxi config answer
  <module> <key> on|off` sets one as `moxi config set` does. A key that is not an install
  choice is refused (exit 3).
- A module may keep one TOML table of rows in a file of its own, which it reads, checks
  and writes itself, and name it in its announcement's `CONFIG_TABLES`
  (`{"defaults": "package.module:NAME"}`, listed by `moxi modules --json` as
  `config_tables`). `moxi config <module> show` lists the table's rows after the module's
  own keys, each named `<table>.<row>`, and `moxi config set` and `unset` of such a key go
  to the module's hook, with a config key's exit codes, `--json` answer and history line;
  the module's warning lines print after the `set` line (on stderr with `--json`).
  `--add` and `--remove` are refused there: a row takes its whole value. A table file that
  can't be read shows as one item with `table_error` and `table_fix`, and the module's
  own keys still show; a config file that can't be read leaves the table's rows listed
  and editable. `path`, `check` and `init` are the config file's alone.
- `moxi paths <module>` prints where a module keeps its files: its data, state, cache,
  config and runtime directories, its config file and each store it declares.
- `moxi doctor [<module>...]` checks the modules, their settings, daemons, timers and
  stores, and exits 1 when a row fails. A module's own check has 10 seconds: one that runs
  past them keeps the rows it gave in time, and a failed row says how many came and that
  the rest was not looked at. `--json` prints the rows as JSON, each with its
  `module`, `name`, `state`, `detail` and `fix`; an `off` row about a part that is not
  installed adds `needs`, naming it: a module (`projects`) or `<module>[<extra>]`
  (`ui[gateway]`). A row that carries them adds `problem`, one plain sentence saying what
  is wrong, and its fix in parts: `fix_words`, what to do in words, and `fix_command`,
  the one command to run, quoted for this system's shell. `fix` is always the whole fix
  as one text (`<words>. Run: <command>` for a fix in parts), null when there is none.
  Each line of the plain report reads state, module, name, the problem when there is one,
  the detail and the fix. `--costs` also measures each module's daemons. `--fix` ends
  each Moxi memory scope whose waiter is gone. `moxi doctor --clear <module> <key>`
  removes a record a program left for the doctor; the fix of a record's row names that
  command.
  In an environment installed from a source tree that holds a source record (below), the
  doctor's `install source` row on module `moxi`, right after its setup versions row,
  compares the install with its branch: `ok` when it is level ("level with main at
  7b8491c9d (updated 2026-12-09 03:09)"); a warning when it is behind ("behind main by 12
  commits that change its packages, the oldest 3h old", the record's update line as the
  fix), was built from uncommitted changes, can't be read in its repo by git, or is
  being updated right now; and a failure when the record can't be read or an update
  started and didn't finish within 10 minutes, since the environment may then hold mixed
  code. Being behind is a warning, not a failure: a branch moves minutes before its
  installs are updated.
- `moxi guide <module>` prints the guide the module's announcement gives as `GUIDE`, read
  from the announcement alone, so it prints while the module's own code can't be
  imported. A module with no guide gives its summary and names `moxi help <module>`, or
  says other packages call it when it has no command. A module that isn't installed or
  can't be read gives the reason and the install line on stderr, and so does a command
  of the core (`moxi guide install`); both exit 2. `moxi guide` alone lists the installed
  modules that have a guide. Like `moxi help`, it writes nothing: no stray check and no
  terminal record.
- `moxi help [<command>|<module>]` prints the command list, or one command's or module's
  help.
- `moxi version` prints the versions of `moxi` and the modules it sees, and, with a
  source record, one line per source tree: `source main 7b8491c9d (level)` or `source
  main 7b8491c9d (behind by 12)`.

An environment installed from a source tree (a checkout of this repository, installed with
uv) can record which tree and commit it came from. Run with the environment's own Python
after each update, `python -P -m moxi.source write --root ~/src/moxi` writes
`moxi-source.json` in the environment's root: each tree's path, the repo it follows (its
origin when that is a local path, else the tree itself), the branch it follows there, its
commit, whether it held uncommitted changes under the installed paths, and those paths
(by default the tree's uv workspace members, `pyproject.toml` and `uv.lock`).
`--repo PATH`, `--branch NAME` and `--paths P ...` give those for the `--root` before
them, so one write records an environment built from several trees, each with its own:

```
python -P -m moxi.source write \
    --root ~/src/moxi --branch main --paths packages/moxi pyproject.toml uv.lock \
    --root ~/src/addons --branch main --paths addon
```

With one `--root` they may also come before it. A root is the top of its checkout and
its paths are relative to it, so a part installed from a subfolder is recorded as its
checkout's top with the subfolder as a path; only commits that touch a source's paths
count as its being behind. The record keeps the old record's file mode, or the umask's
for a new one. `--update TEXT` gives the one line the doctor names as the fix (by default "update this
environment from <root>"); `--state updating` before an update and `--state failed` after
one that stopped keep the last finished record's sources. `--run ID` names the run that
writes, kept in the record: an updating record keeps the start of the update only from
one updating by the same run, so an update started after one that was killed starts its
own clock and the doctor doesn't take it for stalled; with no `--run` the start is kept
from any record that is updating. `moxi.source.carries(repo,
commit)` answers whether the install holds a commit, and `moxi.source.behind()` how many
commits on each source's branch since its commit change its paths, each by asking git in
the source repo.

Long-lived Moxi processes can tell when an update replaced code they already loaded.
`moxi.code.Held(files=None)` records the installed Moxi packages and adds a fail-open
import observer for that process; importing `moxi.code` alone adds nothing. `files` may
map a package name to a placed copy, such as a harness plugin, that the process would load
again after a restart. `moxi.code.look(held)` returns `state` (`current`, `old` or
`unknown`), the changed `packages`, the update time in `since`, and an explanation in
`why` when it cannot decide. Imports and looks read only the stamps of the RECORDs and
placed files, note which files are loaded, and check whether a package new to the process
is installed. When a stamp moved, or such a package is there, they start one background
comparison of the hashes and never wait for it: until it ends a look answers `unknown`,
and a later look gives what it found. Asking for a package that isn't installed changes
nothing. While the newest RECORD is under a minute
old, or one is missing for under a minute, the answer stays `unknown`, and the next
comparison starts when a stamp moves again or that minute is over. Once `old`, a process
stays `old`. On the first read, a RECORD newer than the process means the process started
during that update and is `old`. On Linux the process's start comes from `/proc`, floored to
at most about 20 ms early, not from psutil, which can read it up to a second early; elsewhere,
or when `/proc` can't be read, psutil's start is used. A command that installs and then runs Python in the same
process counts as one process, so it can be asked once to restart; a session started from
an installed environment does not span its own install. An editable install is `unknown`,
because its RECORD does not move with its source.

A module asks `moxi.terminal.person()` whether a run is at a person's own terminal. It
is true only with terminals on both standard input and output, no agent harness above
the run, and a process walk that can place the run and finds nothing Moxi or an agent
started above it. A module that only needs the harness asks
`moxi.terminal.agent()`, which names the harness whose session started the run (a row's
name in the harness table below), or None. The tests read the process tree and the tool
marks a harness sets, on Windows, macOS and Linux. They are fences, not locks: a process
that clears its environment and runs outside the agent's process tree is not caught.
Inside a pytest run that a test kit names, by its pid, in `MOXI_TEST_RUN_PID`, `agent()`
names no harness, so a test run started in an agent's session answers as one in CI; a
process merely called `pytest` passes nothing.

A command a module gives the person to run, such as the one a refusal prints, is
`moxi.terminal.pasted_line(words)`: one line that runs those words when pasted into this
system's shell, a POSIX shell on Linux and macOS and PowerShell on Windows, where the line
reads back the same in Windows PowerShell 5.1 and in PowerShell 7. One word reads back the
same in PowerShell 7 only: one with a space after an odd number of double quotes that each
come right after a backslash. An empty list of words has no line (`ValueError`).

A module names the switches an install settles in its announcement's `QUESTIONS`, and
those a new install turns on in `QUESTIONS_YES`. They get their lines in the list by
themselves, as its timers, services and skills do. Of the units a module declares at run
time (`UNITS_FROM`), those that give `command` are its own and get lines; one that gives
`argv` counts as registered by somebody and gets none. A module adds lines of its own with
`CHOICES`, which names a function (`package.module:function`) that takes the environment
and returns a list of `moxi.choices.Choice(module, state, words, change)`. It only reads,
and returns at once. A core that doesn't know `CHOICES` ignores it.
`moxi.choices.listed(modules)` gives every line.

A setup asks the person with `moxi.choices.ask_own(module, question, suggest=False)`, and
only about something that was theirs before Moxi and that a yes would change. The answer
is True, False or None. None means that nobody answered, as when no person is at the
terminal or the module's setup has finished here before. The setup then leaves what is the
person's as it is. In a setup that `moxi install` runs, a person is there when a person
typed the install, in the terminal they typed it in, or ran a script of theirs there that
installs. An agent's install, a timer's or a service's, and that of a script with nobody
at its terminal have nobody, and so has a setup step that no install started, whatever its
environment says. `moxi.terminal.person()` itself is False in every setup an install runs,
since Moxi started it, so a setup asks with `ask_own` and not by that test.

## The harness table

Moxi knows each harness by one row of facts (`moxi.harnesses`):

| key | what it is |
|---|---|
| `name` | its name in Moxi, a lower-case word: what `agent()` answers |
| `display_name` | the name a person knows it by, for lines and pages |
| `programs` | the bare process names the agent test reads; a name followed by `-` and more counts too, and on Windows a name is matched without `.exe` and case |
| `own_dir_env` | the variable that moves its own folder |
| `own_dir` | its own folder when that variable is unset or empty, `~`-relative or absolute |
| `config_dir` | the folder it reads a person's own files from, such as skills, agents and rules; empty where that is its own folder. A leading `$XDG_CONFIG_HOME/` is that variable's folder, else `~/.config`, on every system. Only a shipped row has one |
| `tool_marks` | variables it sets in the environment of every command its tools run |
| `accounts` | whether its home variable moves both its transcripts and its sign-in, so it may have several accounts (below); only a shipped row says so |
| `signin_status` | the command that says whether its folder is signed in: its arguments, and the JSON fields of its answer for signed in, tier, the provider's plan id and `who`, the one that names the signed-in account (none when the answer names nobody); only a shipped row has one |

Moxi ships these rows:

| name | display_name | programs | own_dir_env | own_dir | config_dir | tool_marks |
|---|---|---|---|---|---|---|
| `claude` | Claude Code | `claude` | `CLAUDE_CONFIG_DIR` | `~/.claude` | | `CLAUDECODE` |
| `codex` | Codex | `codex` | `CODEX_HOME` | `~/.codex` | | `CODEX_CI`, `CODEX_SESSION_ID`, `CODEX_THREAD_ID` |
| `opencode` | OpenCode | `opencode` | `OPENCODE_CONFIG_DIR` | | `$XDG_CONFIG_HOME/opencode` | `OPENCODE`, `OPENCODE_PID` |
| `grok` | Grok Build | `grok` | `GROK_HOME` | `~/.grok` | | `GROK_AGENT`, `GROK_SESSION_ID` |
| `muse` | Muse Code | `muse` | | | `$XDG_CONFIG_HOME/muse` | `MUSE_SESSION_ID`, `MUSE_THREAD_ID`, `MUSE_TOOL_USE_ID` |
| `antigravity` | Antigravity | `agy` | | `~/.gemini/antigravity-cli` | `~/.gemini/config` | |
| `pi` | Pi | `pi` | `PI_CODING_AGENT_DIR` | `~/.pi/agent` | | `PI_CODING_AGENT`, `PI_SESSION_ID`, `PI_SESSION_FILE` |

Of these, `claude` and `codex` have `accounts`: `CLAUDE_CONFIG_DIR` holds Claude Code's
`projects` and its sign-in, and `CODEX_HOME` holds Codex's `sessions` and `auth.json`.
OpenCode's transcripts and sign-in follow `XDG_DATA_HOME`, not `OPENCODE_CONFIG_DIR`, and
the others are not checked. Only `claude` has `signin_status`: `claude auth status`, whose
`loggedIn`, `subscriptionType` and `planTier` say whether it is signed in, its tier and its
plan, and whose `email` names the account signed in (`who`).

An empty `own_dir` means the harness has none: OpenCode has no single folder of its own, and Muse keeps its
files in the system's standard user folders with no variable to move them. An empty `config_dir` means the
harness reads your files from its own folder. `moxi.harnesses.config_dir(name)` gives the folder either way.
Antigravity's row means the agy CLI; its tool marks are not known, since no Moxi build runs it.

The core setting `harnesses` (`moxi config moxi`, labelled Harnesses) holds rows of your
own, beside each row's `skills` and `agents` folders. A row whose name Moxi ships may set
`display_name` and add `programs` and `tool_marks`, which join the shipped ones; it can't
remove them, and its `own_dir_env`, `own_dir` and `config_dir` are not read. A program or tool mark
another shipped harness has is not read from any row. So no row makes the agent test name
fewer harnesses, or name another harness's process. To add a harness Moxi doesn't ship,
give it a row with every key it has:

    moxi config set moxi harnesses --add '{name = "kilo", display_name = "Kilo CLI", programs = ["kilo"], own_dir_env = "KILO_HOME", own_dir = "~/.kilo"}'

From then on the agent test names a command its tools run `kilo`, the terminal record
doesn't record from its shell, lines and pages call it Kilo CLI, and
`moxi.harnesses.own_dir("kilo")` finds its folder. No module has an adapter for it:
launching it, reading its sessions and messaging it come from each module's own code.
Its `own_dir_env` is not in the terminal record.

A harness also needs its row beside a launcher catalog: a catalog whose harness has no
row giving a program or a tool mark passes every agent test, so its shells can't be told
from yours. A harness Moxi ships has its row in `moxi/_harness_rows.py`; one of yours has
a row in `harnesses`.

`moxi doctor` lists the harnesses the table knows in one `ok` row, and warns of a row or
key it skips, a row of yours with no program and no tool mark, and a program or mark of
yours that this terminal's process tree or environment holds, since then every command
run here reads as that harness's.

`moxi.harnesses.binary(name)` finds a harness's program as a user service would run it:
on PATH, else where its own installer puts it under your home
(`moxi.harnesses.install_place`; `~/.local/bin/claude` for Claude Code), since a
service's PATH often lacks that folder.

## Accounts

If you sign in to one harness more than once, each sign-in in its own folder, list those
accounts once in the core setting `accounts` (`moxi config moxi path` names the file):

```toml
[[accounts]]
id = "work"
harness = "claude"
name = "Work"
home = "default"

[[accounts]]
id = "personal"
harness = "claude"
name = "Personal"
home = "~/.claude-personal"
default = true
```

- `id`: letters, digits, `_` and `-`, starting with a letter or digit, and unique. History
  is kept by it, so don't change it. A harness with no rows keeps one account whose id is
  the harness's name, so no other row may take that id.
- `harness`: `claude` or `codex`, the harnesses whose one home variable moves both their
  transcripts and their sign-in (`accounts` in the harness table). A row of another
  harness is refused.
- `name`: the name lines and pages show.
- `home`: `"default"`, the harness's own folder with no variable set (`~/.claude`), or a
  folder. `~` is your home, and a relative folder is under your home.
- `default`: true on at most one account of a harness. A harness's only account is its
  default, and a harness with several and none of them the default is refused.

Two accounts of one harness may not share a folder, nor have one inside the other. Paths
are compared with `~` expanded, made absolute, links followed, and case folded on Windows
and macOS. A row that breaks any of these refuses the whole setting, and `moxi doctor moxi`
says which row and why. While it is refused, Moxi places only into each harness's own
folder, and what it placed in other accounts' folders stays as it is.

With no rows, which is how Moxi ships, each harness has one account: the folder its
variable gives the program reading it (`$CLAUDE_CONFIG_DIR`, else `~/.claude`), so nothing
changes until you list one.

Moxi places a module's skills and agent files into every listed account's folder of
Claude Code and Codex, not just the one `$CLAUDE_CONFIG_DIR` or `$CODEX_HOME` names. A
folder linked to another account's (one account's `skills` linked to another's, say) is
written once, and the link stays. `moxi doctor moxi` names an account whose folder is gone
or can't be read; a reader skips such a folder and goes on, and Moxi never makes a listed
account's folder.

Modules read the list through `moxi.accounts`: `listed(harness)`, `default(harness)`,
`by_id(account_id)`, `account_for_path(harness, path)` (the account whose folder holds
`path`) and `env_for(account)` (the one variable a program needs to run as that account:
the harness's home variable set to its folder, or removed for `home = "default"`).

## What it does outside its own folders

The core keeps its own files in the usual places for this system (`moxi paths moxi`
names them). Beyond those, `moxi install <module>` may write in three places on your
behalf, and `moxi uninstall` removes what it wrote:

- Skills and agent files a module ships, placed where each agent reads them: Claude Code's
  `~/.claude/skills` and `~/.claude/agents` (under `$CLAUDE_CONFIG_DIR` when that is
  set), and Codex's `~/.codex/skills` and `~/.codex/agents` (under `$CODEX_HOME` when
  that is set), and the same folders of every other account the core setting `accounts`
  lists. `moxi install` places a module's skills only with `--skills`; once placed, later
  installs keep them up to date. They are links to the installed package on Linux and macOS
  and copies on Windows (the core setting `skills.form`), and the core settings
  `skills.harnesses` and `harnesses` choose the agents and folders. A module can have one
  item copied on every system, with `form="copy"` on its `moxi.place.Item`.
- A module's daemons and timers, written as systemd user units in
  `~/.config/systemd/user` (launchd agents on macOS, Task Scheduler tasks on Windows).
  On macOS each step that boots a job out (a changed unit, a removed one, a stop or a
  disable) waits until launchd has ended it, at most 5 s, before anything loads it again;
  at that bound the step fails and says so. A start of a job launchd still has loaded
  answers at once; one that finds a job launchd is still ending (a bootout by hand, say)
  waits for it to go, at most 5 s, then loads it, and fails with words that say so when
  it is still there.
  On Windows a task runs with your user and system PATH, read at each start. On Linux and
  macOS a unit runs with the PATH your terminal last recorded, written into each unit and
  refreshed by `moxi install <module>`; on Linux, if your own `~/.config/environment.d` sets
  PATH, Moxi writes none and your units use that. `moxi doctor` says when a program is
  missing from a unit's PATH.
  Each run of a timer goes through the core's gate, `moxi run`, which also reads the
  timer's pause record, `pauses/<module>-<name>.json` in the core's state directory.
  While an entry of it is kept, or its end is still ahead, the gate runs nothing and
  writes one run line with the result `paused` and exit 0 (a skip, not a failure, to
  systemd for a wrapped timer); past the end the next run goes on with nobody acting.
  The schedule itself stays on, and no switch changes. A record that can't be read runs
  nothing either: its run line reads `unreadable` with exit 3, as for a switch that
  can't be read, and carries `pause_file`, the record's path, which `moxi doctor` names.
  A daemon's gate never reads a pause record.
  A command run by a timer or a daemon can ask which unit's run it is in with
  `moxi.run.run_unit()`. The gate's command gets `<module>/<name>` while the gate runs.
  For a wrapped Linux timer, the lookup finds the invocation's start stamp in the asking
  process's own Moxi home until `--result` clears it. A wrapped command that keeps a
  different Moxi home gets None.
  `moxi.units.armed_timers()` reads the account's armed timer refs without changing them:
  user-side and transient systemd timers, scheduled plists in `~/Library/LaunchAgents`,
  or this user's time-triggered tasks outside Task Scheduler's Microsoft folder. Its
  `problem` says why when they could not all be read.
  `moxi.units.hold(ref)` keeps a foreign daemon's changed definition from its next start
  without stopping the current process, and `release(ref)` removes that hold without
  starting the daemon. systemd gets a marked failing condition; launchd and Task Scheduler
  get disabled overrides, and Moxi records each one in its state directory. `status(ref).held`
  reports only a hold Moxi placed, never a daemon you disabled yourself, and `release` leaves
  a daemon that was disabled before its hold disabled. If you enable a held daemon by hand,
  it is no longer held. `hold` refuses a timer. The hold does not change
  `definition(ref).digest`. After the current process exits, systemd and Task Scheduler keep
  the daemon off; launchd may restart its old loaded definition until the next login.
  Each file is marked as Moxi's, and a file Moxi didn't write is never touched unless
  `--replace` moves it aside. A link already pointing at the module's own skill (one you
  moved there by hand, say) is taken over as Moxi's, with no flag. A skill or agent file
  in the way is first compared with the module's under `--replace`: equal, it is
  replaced; different, `moxi install` asks at your own terminal, refuses anywhere else,
  and replaces it without asking with `--accept-diff`. A place that fails
  after the move puts the file back. `moxi.place.move_aside` moves a path no placement
  holds into the same `displaced/` folder the same way, for a module that clears one.
  The core records every module daemon and timer write in `unit-writes.json`. Python code
  can read that record with `moxi.units.written`, read the program a unit would start now
  with `moxi.units.program`, and copy the current files before restoring the recorded
  program with `moxi.units.put_back`. `moxi.units.differs` names each part of a unit that
  is not as Moxi wrote it: a file, a drop-in of the person's that changes the program,
  a drop-in beside it, a pending reload. `put_back(..., whole=True)` copies and restores
  every such part, not the program alone; a Windows task and each of its triggers keep
  the on or off they have, and on macOS the next restart of a daemon put back loads its plist again, so Moxi's program
  is the one that starts. A record file it can't read, or one a newer Moxi
  wrote, is left as it is and named: `written` raises `moxi.units.WriteRecordError`.
- Whatever the module's own setup does, which its README describes.

A module that runs a command with `moxi.proc.run(..., end_leftovers=True)` has every
process that command started ended when it ends, however it ends: the command's process
group, and every process carrying its `tag` in `MOXI_RUN_TAG`, one that started a session
of its own included. On Windows the command's Job Object ends its tree, also when the
module's process dies. A process started with an environment built from scratch that also
left the group is not reached. This holds with the command's output to a file (`output=`),
or once its pipes close: with `capture=True`, a leftover that keeps stdout open keeps the
run waiting until its timeout.

A module that passes `moxi.proc.run` or `spawn` a memory cap (`cap=`) starts its command,
on Linux with a systemd user manager, in a transient scope of that manager,
`moxi-<name>-<12 hex>.scope` in `moxi-<group>.slice` (the cap's kind, `run` or `job`,
before the name where the name alone would read as the other kind), which ends when the
process that started it ends; before each such start it ends any Moxi scope whose starter is gone and
clears any that failed. A cap in the `tests` group sets that slice's MemoryMax to
`memory_cap.tests_max_mib` as a runtime property, which a reboot clears. On Windows the
command runs in a job object, and elsewhere under a watching process. Every cap ships
off: the `memory_cap` settings, all false or 0, turn each on, and `moxi doctor moxi`
names the backend this machine gets.

A module that has to say how such a scope ended asks `moxi.proc.memory_kills(scope_path,
since)`. On Linux it reads the system's log with `journalctl` and lists every process the
kernel ended for memory in that scope since that time: its pid, its name, the time, and
whether the scope's own limit was reached, another group's, or the whole machine ran out.
Given the unit's name it also says whether systemd-oomd ended the unit. It decides
nothing: the module knows which process's end ended its work and looks for that pid, so
a browser the kernel ended hours earlier is not taken for the reason a session ended. Its
answer says when the log could not be read (this user may not read the kernel's log, or
`journalctl` did not answer within 10 seconds) and when the log starts later than the
time asked for, since the kernel's lines are read for this start of the computer only.
On macOS and Windows it says that there is no such log and reads nothing.

`moxi.proc.suggested_cap()` gives the memory limit to suggest for one agent session on
this machine, so that every module suggests the same: a sixth of the machine's memory, at
least 4096 MiB, rounded up to the next 512 MiB, and half of that for swap, rounded up
the same way (5632 and 3072 MiB on 32 GB, 4096 and 2048 MiB on 8 and 16 GB). Where no
limit for a session can be made it suggests nothing and says why. It changes no setting.

A module that runs git does it with `moxi.git.run(root, *args)`. Its answer's `state` says
whether git did it, refused, found no repository, ran out of time or couldn't be started,
and `said` holds the reason in one line. The folder given decides the repository: git's own
variables in the shell (`GIT_DIR`, `GIT_INDEX_FILE` and the rest) are left out. git asks for
no password unless the call says a person may answer (`asks=True`).

A shortcut (`moxi shortcut`) is a small script written beside the `moxi` on PATH.

## Install

```sh
uv tool install moxi
moxi install <module>
```

`moxi install memory`, for example, installs memory with turns, sessions and secrets,
which it requires, and runs their setup. It ends with a list of what is on, what is off
and what else you can add, such as memory's optional extras, with the commands for it.
`moxi modules --choices` shows that list again.

Only the core provides the `moxi` command. `moxi install <module>` adds the module to the
`moxi` tool's environment and runs its setup. A module installed on its own, such as
`uv tool install moxi-comms`, brings no `moxi` and lands where `moxi` can't see it; `moxi`
says so once, with the commands that move it.

uv puts only the core's own scripts on PATH. A module's other scripts stay in the `moxi`
tool's environment, so run one by its path there, for example comms' daemon:

```sh
"$(uv tool dir)/moxi/bin/moxi-comms-daemon"
```

On Windows a module's script is `Scripts\<script>.exe` in the same tool directory; in
PowerShell, `& "$(uv tool dir)\moxi\Scripts\<script>.exe"`.

### Other environments that use Moxi

A project of yours may run Moxi packages from its own venv, as a library, and read the
same config files as your `moxi`. After `moxi` is updated that copy can lag behind, and a
key the new copy writes can stop it from starting. Register each such environment in the
core's `dependents` setting, with the command that brings it level if it has one:

```sh
moxi config set moxi dependents --add '{ name = "gateway", env = "~/src/gateway/.venv", sync = "make -C ~/src/gateway sync" }'
```

The `dependents` key is itself new, and a copy of Moxi from before it refuses a core config
that holds it. So bring each environment level first (run its sync command), then add its
row.

On Windows, a program of yours that imports a Moxi package finds other programs as it did
before; only Moxi's own programs search `PATH` alone. Moxi's own are its `moxi` and
`moxi-...` commands and the modules named `moxi` or `moxi_...` run with `-m`, so give a
module of yours that you run with `-m` another name.

`moxi doctor moxi` (and `moxi doctor`) then shows a `dependent <name>` row for each: `ok`
when its Moxi packages hold the same code as this install's, `warn` when they differ (by
version, or by files at the same version), `fail` when that environment's own `moxi config
<module> check` refuses your config. Only what differs is checked there, and the check
writes nothing. The rows are on module `moxi`, so `moxi doctor comms` doesn't show them.
The check reads the config files this `moxi` names: a service there that runs with its own
`MOXI_HOME`, or a module's own config variable such as `MOXI_COMMS_CONFIG_HOME`, reads
other files, which the row doesn't check. A module installed in a registered environment
is not reported as installed outside this `moxi`.

## Times

Moxi shows every time in one zone and one clock, set as two core settings:

    moxi config set moxi time.zone America/Chicago   # an IANA name, or machine
    moxi config set moxi time.clock 12-hour          # 12-hour, 24-hour, or machine

Both start at `machine`: this computer's own zone and locale, read from its settings
(`/etc/localtime` and the locale files on Linux, the system preferences on macOS, the
registry on Windows), not from a shell's `TZ` or `LANG`, so a daemon and a terminal agree.
`moxi config unset moxi time.zone` goes back to the machine's. `TZ=UTC moxi ...` shows one
command's times in another zone. `moxi doctor moxi` names the zone and clock in use and
where each came from. Stored times (files, `--json`, logs) stay in UTC.

`moxi doctor moxi` has a `disk` line: the room left on the disk that holds your home
folder ("81.0 GiB of 641 GiB free on the disk of your home folder; no limit is set
(disk.min_free_gib)"). Where Moxi's data, state, cache or config folder is on another
disk, the line names the one with the least room. It sets no limit until you give one:

    moxi config set moxi disk.min_free_gib 60        # in GiB; 0 sets no limit

From then on the line fails while less than that is free, and says to free some space or
lower the limit. The figure is what the system reports as free for your files. Some
filesystems, btrfs among them, keep their file records in an area of their own that can
fill first, and the line does not see that.

## Troubleshooting

**`moxi: command not found` after installing a module.** Only the core provides the
`moxi` command; a module installed on its own doesn't. Install the core, then add the
module to it:

```sh
uv tool install moxi
moxi install <module>
```

**A module's own command is not found.** `moxi install` adds a module to the `moxi` tool,
and uv puts none of a module's scripts on PATH. Run the script by its path:
`"$(uv tool dir)/moxi/bin/<script>"`. On Windows the script is `Scripts\<script>.exe` in
the same tool directory; in PowerShell, `& "$(uv tool dir)\moxi\Scripts\<script>.exe"`.

**`moxi` says a module is installed outside this moxi.** That copy is in another
environment, where this `moxi` can't see it. Run the two commands the line names: `moxi
install <module>` puts the module in this `moxi`'s environment, and the other removes the
outside copy.

**A shortcut fails with `moxi: not found`.** Its environment was removed. Delete the
shortcut file, or reinstall.

## License

MIT. See [LICENSE](https://github.com/CodeManEthan/moxi/blob/moxi-v0.1.16/packages/moxi/LICENSE).
