# Changelog

## Unreleased

## 0.1.10 (2027-01-01)

- 0.1.9 was never published on PyPI. An upgrade from 0.1.8 brings the changes listed
  under it below as well.
- A session whose last request came while a slow tick of the Watcher ran keeps its clock:
  each session is read at the time of its own read, and that time is its record's
  `read_at`, so a stamp made during the tick no longer reads as one from the future and
  the timer goes on asking about it. A stamp past its read by more than the skew limit
  still reads `future-stamp`.
- An OpenCode 2 session has a clock: cache reads it from OpenCode 2's store through
  sessions, its last request the newest assistant message's (not a compaction's or a
  child session's), counted from that message's creation. Rows that are neither a user
  nor an assistant message are passed over. `api.STORES` names the stores whose clock
  cache reads, `opencode-2` among them; a caller looks for the name, and no interface
  number marks it.
- The Watcher's doctor sentence now matches how many sessions or accounts it names:
  two long-running sessions are two, not several, and one uncovered session is one.
- The doctor now says what is wrong with the Watcher in one plain sentence, and gives
  the remedy in words with a command to copy where one command runs on its own. Cache
  has its short line on the Modules page, and the Watcher has a name, a purpose and what
  stops without it.
- A Watcher that is stopped or not reading, with no session to list, stands alone on the
  Cache page: no `Sessions` heading over an empty box.
- The Cache page takes the kit's look: a title over a line of counts, the sessions as one
  boxed table grouped warm and cold with a status mark before each state and a chevron
  that opens a row in place, the empty state inside the sessions' section, and the
  Watcher in a box of its own.

## 0.1.9 (2026-12-24)

- A Codex session with memories off reads its clock: the `memory_mode` key on its line 1
  no longer makes it `unknown`, `not-whole`.
- A Claude clock's `response_s` runs from the newest stamped input before the clock
  request, so a prompt typed while a tool ran no longer stretches it by the whole wait:
  that prompt's line stands after the tool result but carries the older typing time.
- A change of `timer.subscriber`, the programs the watcher starts for you, is now the
  operator's (`CONFIG_FENCE`): `moxi config set` (`--add` and `--remove` included) and
  `unset` from a run that isn't theirs ask their approval and write nothing, and
  `--request ID` after a yes makes that change once.
- A new Codex 0.172.0 thread that has made no request yet reads `fresh`, its
  `additional_tools` line among those a new thread writes.
- The watcher keeps a clock record for each Codex session turns' Codex host runs, on Linux
  and macOS, with the host's pid and `account` null, from turns' list alone. It finds the
  rollout under the sessions folder the host reports and reads the clock with a read-only
  drift store when the session is new, the rollout, the folder or the drift record
  changes, or the last read was `unknown`; a session the host reports no folder for has a
  record with no clock. Each record leaves only by its own harness's live list. The new
  `api.TIMED_HEADLESS_HARNESSES`, `("codex",)`, names it for a launcher that offers cache
  settings only where it refuses them in a window; `api.TIMED_HARNESSES` is unchanged.
  `api.last_requests("codex", thread, cache_source=...)` gives the main thread's newest
  request and each subagent thread's, at any depth. The watcher's doctor row leaves out a
  Codex record that reads `unknown`, and its not-reading fix names Codex launches too.
- A Claude session whose newest requests up to the read's bound are all synthetic reads
  `unknown`, code `limit-blocked`, since when, not "no request found"; a read that can't
  finish names the line it couldn't parse.
- The watcher watches every Claude account the core lists (`moxi.accounts`): it runs
  `claude agents --json` once per account with that account's environment, reads each
  account's sessions folder, and finds a session's transcript under its account's projects
  root first, then across every root sessions reads. Each clock record carries `account`,
  its account's id. One account whose list can't be read leaves the others' records
  written and its own kept as they stood; the reading's new `unread` names it with why,
  the timer holds what it keeps of that account's sessions (`Timer.tick`'s `held`), and
  `moxi cache doctor` and the watcher's doctor row name it. With no
  `accounts` rows the watcher reads its own folder, as before. The watcher's
  `claude_binary` and `install_place` are gone: it finds `claude` through the core
  (`moxi.harnesses.binary`). `Watcher` takes `accounts` and no longer takes
  `projects_root` or `session_files_dir`.
- The watcher names each live Claude session turns lists that has no clock and that no
  watched account holds, with the Claude folder the session uses, in its reading's new
  `uncovered`. The watcher's doctor row and `moxi cache doctor` warn about them; they no
  longer count as sessions without a clock, so the row doesn't fail for them.
  Interface 2's `api.uncovered()` gives them to other modules, and None while the watcher
  isn't reading; its `api.uncovered_fix(entries)` and `api.claude_dir_words(claude_dir)`
  give the fix and folder words cache's own row uses, so another module's row says the
  same.
- cache's page names each account whose live list the watcher could not read: the
  Watcher row says `Not listing <names>`, and the clocks answer's `reading` carries
  `unread`, those accounts' names. Why is left out, since it may hold a path.
- Interface 2 adds `api.lifetime_s(harness, provider, model)`: the seconds the lifetime
  table counts for a model, 0 for a free one and None for one with no row.

## 0.1.8 (2026-12-18)

- The watcher keeps clock records for the OpenCode sessions turns' OpenCode host runs,
  from turns' live list alone, with the host's pid and its report of the session's
  database (`cache_source`) and default agent's model (`agent_model`). A tick whose
  `claude agents` can't be read still writes OpenCode's records, and a record leaves only
  at a tick that read its own harness's list. An OpenCode clock is read when the database
  or its `-wal` file changes, when the host's report changes, when the last read was
  `unknown`, or at least every third tick (`watch.OPENCODE_EVERY`). A session whose host
  reported nothing reads `unknown` and its record has no clock. Each record carries its
  session's harness. The timer's `tick` takes `held`, the sessions whose list the watcher
  couldn't read this tick, and keeps its state for them.
- `api.TIMED_HARNESSES`, `("claude", "opencode")`: the harnesses the watcher times.
- An OpenCode clock with a lifetime carries `response_s` 0.0, since its stamp is already
  at or before the request's start.
- `api.last_requests` reads OpenCode sessions too, with `cache_source`: the main
  session's last request, the clock's, and each child session's newest, at any depth,
  through sessions' child listing.
- The watcher's health row leaves `no-cache` records and OpenCode records that read
  `unknown` out of its no-clock rule, and its not-reading fix says that stopping the
  watcher or uninstalling cache also stops keep-warm and recycle on expiry for OpenCode
  launches.
- cache reads Pi sessions: `api.read("pi", session_id, cache_source=...)` and
  `moxi cache read --harness pi` give a Pi session's clock from its session file, found
  through sessions under the Pi sessions root the caller names, or every Pi root sessions
  knows. The clock is the newest request in the file that renewed the session's cache (an
  assistant message that did not end in error, a cache-warming usage entry, or a fork's
  copied request), stamped at its start where Pi records one; summaries, other usage
  entries and errored messages are passed over. Only
  `anthropic-messages` on the `anthropic` provider has a lifetime: an hour where a request
  wrote the hour tier, else five minutes (`ttl_source` `tier`, or `default` when no
  request named one); any other API or provider reads `no-cache`, `no-row`. A
  `model_change` after the last request to another model or provider, a compaction or a
  `thinking_level_change` reads `cold`, `changed`. `HARNESSES` gains `pi`, last, and cache's page names Pi sessions. The
  watcher and the timer don't time Pi sessions.
- `api.last_requests(harness, session_id, *, projects_root=None, now=None)` reads the
  times of a Claude session's newest requests: its main conversation's, the request the
  clock reads, and each subagent's, from sessions' `subagents` and a backward read of
  each subagent's file. It answers a `Requests`, `read` with the times (`main_at`, and one
  `SubagentRequest` per subagent; none when the session has no subagents), or `unknown`
  with a code and a reason when a request can't be ruled out: a transcript or a
  subagent's file that can't be read, or holds lines that will not parse and no request
  (`malformed`), or a subagents folder that can't be listed (the new code
  `subagents-unreadable`). The clock itself still reads the main conversation only.
- cache declares a `HEALTH` check for its `watch` daemon, the `daemon watch health` row
  `moxi doctor` shows while the watcher's unit is active. It fails when the watcher reads
  `not-reading` or `stopped`, in the words of `moxi cache doctor`'s watcher line, and when
  two or more live records whose session's process started at least 30 minutes ago exist
  and none of them has a clock; it warns for one such record, and when the watcher has
  been active over 10 minutes with no reading written. Otherwise it is `ok` with the count
  of live records and clocks. An active watcher whose clock never fires no longer reads
  healthy.
- Every timer ask starts through the core's detached spawn on every system and writes its
  stdout and stderr to a file of its own, `STATE/cache/asks/<at in ms>-<n>-<subscriber>.log`,
  made before it runs. Linux and macOS asks no longer write into the watcher's stderr. When
  the watcher reaps an ask whose file is not empty, it copies the file's last 4 KiB, cut to
  whole lines and prefixed with the subscriber and the session, into its own log, with one
  line naming the file and the bytes left out. The bounds that held on Windows hold
  everywhere: an empty file is deleted, a file keeps its last 256 KiB, 32 files are kept.
  An ask that could not start is named in the watcher's log too. An ask still running when
  the watcher is ended without its cleanup (the Windows task's stop, or a crash) gets no
  timer log line; its own file is its record.
- Clock records carry `process_started`, the start time of the session's process, or null
  when it can't be read. The timer asks about a session only while `moxi.proc.alive`
  confirms that process, so a process that has ended or a reused pid starts no ask; the
  watcher's log names it once and `moxi cache timers` shows it. A record without the field
  starts no ask until the next tick rewrites it.
- On Windows a subscription with `requires_env` is refused at load ("Windows shows only
  a process's current environment, not the one it started with"), and so is one whose `run[0]` is a `.cmd` or
  `.bat` file, judged as Windows opens the name, since cmd.exe would read its words; name
  cmd.exe itself as `run[0]` to run one. `api.asking` gives the unconditional names there
  and no longer answers null. The `timer requires_env` row cache added to `moxi doctor` is
  gone: the refusal shows in `moxi cache timers` and `moxi cache doctor`.
- The timer log is created 0600, and cache's state directory, the clock records' directory
  and the drift record's are made private through the core. Clock records and the drift
  record are written with the core's atomic write, the drift learner's lock is the core's
  lock, and `claude agents --json` runs through `moxi.proc.run`.
- The watcher finds Claude at Claude Code's install place under the home when it is not on
  PATH on every system, `claude.exe` under the profile on Windows.
- With turns installed (the new `turns` extra), the watcher gives a clock record to each
  live Claude session turns lists that `claude agents --json` does not, such as a
  headless session turns' Claude host runs, with the host's pid: each tick that reads the
  live list also calls `turns.sessions()`. A `turns.sessions()` that raises is logged once
  until it answers again, and the tick keeps `claude agents`' list; a list that can't be
  read still writes nothing, turns' sessions included.
- A package whose metadata can't be read no longer fails the timer's tick, `moxi cache
  timers` or `doctor`. The timer keeps your config's subscriptions and those of the modules
  read before that package; the modules read after it go unread until it is fixed.
- The watcher's timer reads the modules' timer entries again when a package is
  installed, upgraded or removed, and at least every five minutes, rather than at every
  tick.

- Every time cache shows now follows the core time zone and clock settings: the timers
  and watcher lines, a Codex lifetime's lowered date, and the page's times and day words.
  The page uses ui's shared formatter and needs moxi-ui 0.2.9 or later.

- The page names session harnesses from the core harness table.
- The watcher resolves Claude Code's folder through the core harness table. On Windows it
  follows `USERPROFILE` when `HOME` is absent, and a configured
  `CLAUDE_CONFIG_DIR="~/x"` now expands under the supplied environment's home instead of
  being read as a literal `~` folder.


- `moxi cache timers` said "not asked: the process lacks the process's environment cannot
  be read" for a `requires_env` subscription where a process's environment can't be read
  (a process that is gone or another user's). It says "not asked: the process's
  environment cannot be read"; `timer.ENV_UNREAD` names that entry of `missing_env`.
- moxi-cache supports Windows, macOS and Linux. Its metadata names all three and no longer
  declares an operating-system classifier exception, and its README's install words name
  the three systems and their units: a systemd user unit, a launch agent, a Task Scheduler
  task.
- On Windows cache's page is served on the core's per-home pipe address, which moxi 0.1.12
  brought: a browser shell started under an older core must be restarted after the core's
  upgrade before cache's page answers.
- With launcher installed, a warm row whose launch carries launcher's `next_keep_alive_at`
  ends line two in it, in place of the cost: `next keep-alive 19:49`, or `next keep-alive
  due` once that time has come. A null or missing time, or a failed read, draws nothing.
- With launcher installed, the page reads launcher's `/api/running` and `/api/state` and,
  at the desk, follows its topics `running` and `sessions`. A row a running launch holds
  is named and placed by the launch (`slot 4 · atlas-api`), carries launcher's keep-warm
  case while warm (`kept warm while …`, or `goes cold at` with `waiting on N agents`, the
  row first, a warning with nothing to press: keep-warm is set at launch), and opened, the
  effort on its `Session` line and a `Keep warm` line.
- With usage installed, the page reads usage's `/api/session` and `/api/prices`: line two
  ends in what going cold costs, and an opened row has an `If cold` line with a `Usage`
  link. Without either module, or while its read fails, its pieces are not drawn.
- A Claude or Codex clock carries `response_s`: the clock request's stamp minus the
  stamp of the input it answered, the newest prompt or tool result written before it.
  The input is written before the request is sent, so `response_s` is never shorter than
  the response; adding it to `age_s` gives the cache's age from the request's start.
  None where the read finds no such input. `kind`, `age_s` and `ttl_s` read as before.
- The render audit hook moved to the core as `moxi.render`; `moxi_cache.render` is
  gone. `moxi cache segment` installs the core's hook, which refuses the same things.
- cache needs moxi 0.1.11 or later, for that hook.
- `Segment` is a plain class, not a dataclass, so loading the segment module no longer
  loads `dataclasses`. It keeps its fields, equality, hash, `coloured()` and `as_dict()`,
  and still refuses assignment, now with a plain `AttributeError` (`dataclasses`'
  `FrozenInstanceError` was one).
- `Segment`'s `dim` is keyword-only: `Segment(text, band, age_s, ttl_s, dim=True)`.
- `records.Watching` is a plain class, not a dataclass, for the same reason: the segment
  module imports `records`. It keeps its fields, equality, hash and repr, and refuses
  assignment with a plain `AttributeError`.


- Every setting carries page fields, which `moxi config cache show --json` prints and
  the settings page draws: a plain label, a line where the label can't carry it, and
  the unit of each time in seconds. cache needs moxi 0.1.9 or later.
- Public names renamed for the naming rules (callers passing the old keyword or reading
  the old name must change): `moxi_cache.api.asking`: `environ` is now `env`.
- Each clock record carries `asks`: the names of the timer's subscriptions the watcher
  that wrote it will ask about the session when their window comes, by the environment
  the session's process started with. It is null while the watcher's timer has loaded
  nothing. The record format's version stays 1 and `asks` is optional, so a record
  without it, from an older watcher, is still a record.
- The watcher loads the timer's subscriptions once before its first tick, so the first
  tick's records carry `asks` too.
- The timer reads a session's process environment once per process while the session is
  live, and again each tick only for one it can't read. It reads none when no loaded
  subscription has a `requires_env`.
- `api.asking(environ)` says what a watcher started now would put in `asks` for a process
  with that environment, by the timer's own check of the installed modules' and the
  config's subscriptions. It gives None where a process's environment can't be read, and
  starts nothing.
- A watcher already running when cache updates to 0.1.6 writes no `asks` until it
  restarts on 0.1.6.


- The watcher writes its reading, `watch.json` beside the clock records, after every
  tick: when it last ticked, when it last listed Claude Code's live sessions (null until
  it has) and the records' `stale_after`. The file stays when the watcher stops.
- A watcher already running when cache updates to 0.1.5 writes no reading until it
  restarts on 0.1.5. Until then the page and `moxi cache doctor` judge the watcher by the
  clock records, as before.
- `moxi cache doctor`'s watcher line leads with what the reading says: the watcher is
  reading, running but not listing Claude's sessions since a time, or stopped at a time.
  With no reading file the line is as before.
- The page server's `/api/clocks` and its topic carry the watcher's reading and the
  server's local date (`today`); the topic publishes when the date changes.
- Two new reads on the page server, neither the gateway's. `GET /api/names` names every
  session with a clock record, in the records' order, through sessions'
  `session_facts`: its typed name, folder and start, and whether sessions holds it, with
  the server's date and the account's home folder. `GET /api/session?session=` sends the
  model of one session with a clock record, through sessions' `session_opened`, and
  nothing else it read. A read that raises answers `error` or a null model, and is
  logged once per class.
- cache's page is redrawn. Each session is a row named as the Sessions page names it,
  never by its id, in two groups, `N warm` and `N cold`: warm rows say `warm until` a
  time, soonest first, and cold rows `cold since` a time, most recent first, each with
  its last request under it. Sessions whose record holds no clock time sit behind one
  line, `N with no cache reading`, that shows and hides them, each saying what its
  record says and its code. A row opens in place to its times to the second, the time
  left or since, the lifetime in words, a `Read` line when its record is old, its
  harness, model, start and folder, a `Sessions` link when sessions holds it, and
  `Copy id`. Any number of rows stay open across a refresh.
- The page's foot says when the records were last read and links to cache's settings.
  A Watcher row above the groups says when the watcher is running but not listing
  Claude's sessions, when it stopped, or that there is no reading yet, with the command
  that starts it and `Copy`. The empty state is said only when a fresh reading backs it.
  The names that could not be read, a failed read and the page server's error are each
  one line at the end of the page, and the rows last read stay.
- The page no longer has its own heading, places no chip, and draws no colour for bad
  news: no green, amber or red, no accent bar and no bordered rows. The chip itself is
  unchanged and still offered to other pages.
- cache needs moxi-sessions 0.2.8 or later, for `session_facts`.

## 0.1.4 (2026-11-08)

- Config keys `claude.ttl_seconds`, `watch.tick` and `segment.warn_before` are now
  `claude.ttl_s`, `watch.tick_s` and `segment.warn_before_s`. An old key, set in the
  config file, is refused, naming the new one.
- `moxi cache read --json` prints each session's `age_s` and `ttl_s` where it printed
  `age_seconds` and `ttl_seconds`.
- Public names renamed for the naming rules (callers passing the old keyword or reading
  the old name must change): `moxi_cache.api.Clock`: `age_seconds` is now `age_s`;
  `moxi_cache.api.Clock`: `ttl_seconds` is now `ttl_s`; `moxi_cache.api.projects_root`:
  `environ` is now `env`.
- A lifetime row's `ruling` key is now `basis`: the stated reason a number is counted
  where the source doesn't promise it. A row in your config that still says `ruling` is
  read as `basis`; a row that says both is refused. `Row.ruling` is now `Row.basis`.
- The shipped rows' `evidence` says what was measured and when.
- The README installs from PyPI, says what a lifetime row needs, and its links work from
  PyPI. The package declares keywords and classifiers.

## 0.1.3 (2026-11-07)

Not published.

- `moxi cache service install|remove|status` is removed. `moxi install cache` writes the
  watcher's unit.
- `moxi cache doctor`'s `service:` line is now `unit: cache/watch (<id>): <state>`, read
  from the core's unit status, with the id the supervisor knows the watcher by in this
  home.
- cache needs moxi 0.1.6 or later, for that id.

## 0.1.2 (2026-11-07)

Not published.

- The `ui` extra needs moxi-ui 0.2, where the page-server base now lives as
  `moxi_ui.loopback`.

Since 0.1.1, summarised from the repository's history:

- cache reads Claude Code, Codex and OpenCode sessions through the sessions module's
  readers, and needs moxi-sessions 0.2.
- With the `ui` extra, cache has a page and a chip in Moxi's browser shell, served by a
  page server of its own. `moxi_cache.api` lists the watcher's clock records.
- The watcher is declared as a daemon for the core to write as a unit, and the module
  imports on Windows.
- Python 3.12 or later.

## 0.1.1 (2026-10-22)

- A README and the MIT license.
- The module's invariants are stated in plain words, and test fixtures and names say
  what they are. The lifetime table's reasons drop their dated prefix.
- The source distribution lists the paths it includes.

## 0.1.0 (2026-10-21)

The first public release.

- `moxi cache read`: a session's cache is `warm`, `cold`, `fresh`, `no-cache` or
  `unknown`, with its age and lifetime, for Claude Code, Codex and OpenCode.
- A shipped lifetime table for Codex and OpenCode, which your config can extend.
- A watcher that keeps a clock record for each live Claude Code session, a status line
  segment, and a timer that runs subscribed commands before or after a cache expires.
- Python 3.11 or later.
