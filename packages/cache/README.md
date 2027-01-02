# moxi-cache

Moxi's cache module tells you when an agent session's prompt cache goes cold. A read gives
a session's cache one of five kinds, `warm`, `cold`, `fresh`, `no-cache` or `unknown`,
with its age and the lifetime it counts, and a reason code whenever it gives `no-cache` or
`unknown`. It reads Claude Code sessions through the sessions module's transcript reader,
Codex threads from their rollout files, OpenCode sessions from OpenCode's database,
opened read-only (OpenCode 1's tables and OpenCode 2's, through sessions' reader), and Pi sessions from their session files through sessions' Pi reader.
Codex and OpenCode lifetimes come from a lifetime table shipped with the
module, keyed on harness, provider and model, which you can extend in cache's config. A
watcher keeps a clock record for every live Claude Code session and every OpenCode and
Codex session Moxi turns' OpenCode and Codex hosts run, a status line segment
shows a session's cache age from that record, and a timer runs the commands that modules
or your config subscribe, at set times before or after a session's cache expires. cache
says what a session's cache is and leaves what to do about it to the caller. Other Moxi
modules import it through `moxi_cache.api` (comms, with its `cache` extra, holds a send
while the recipient's cache is cold), and it adds these commands:

- `moxi cache read SESSION... [--harness claude|codex|opencode|pi] [--source PATH] [--json]`
  prints each session's kind, age and lifetime, or why it reads `no-cache` or `unknown`.
  It writes nothing.
- `moxi cache segment SESSION [--color|--json]` prints a Claude Code session's status
  line segment from the watcher's record, such as `cache:12m3s`, and nothing when there
  is no record.
- `moxi cache watch` runs the watcher in the foreground. `moxi install cache` writes it
  as a unit of your system's supervisor (a systemd user unit on Linux, a launch agent on
  macOS, a Task Scheduler task on Windows) and starts it; `moxi cache doctor` shows the
  unit, the id the supervisor knows it by, and its state.
- `moxi cache timers [--json]` lists the timer's subscriptions, the refused ones and why,
  and when each subscription next asks about each live session.
- `moxi cache doctor` checks the config, the lifetime table, the drift record and the
  watcher, and exits 1 when something there stops reads.

A Pi session's clock is its newest request that renewed the session's cache: an
assistant message that did not end in error, stamped when Pi started it, or a usage entry
Pi's own cache warming writes when it refreshes the cache. Compaction and branch summaries,
other usage entries and errored messages are passed over. A
fork's requests copied from its parent count, so a new fork reads by its parent's last
request. Only a request on Anthropic's own Messages API (`anthropic-messages` on the
`anthropic` provider) has a lifetime, read from the cache tier the requests wrote as for
Claude Code: an hour only where a request wrote the hour tier (`PI_CACHE_RETENTION=long`),
else five minutes. A request on any other API or provider reads `no-cache`, code
`no-row`. A model change, a compaction or a thinking level change after the last request
reads `cold`, code `changed`. For Pi,
`--source` is the Pi sessions root; with none, every Pi root sessions knows is asked. Pi
keeps its own cache warm while idle, so the watcher and the timer don't time Pi sessions.

The watcher times the Codex sessions turns' Codex host runs, so on Linux and macOS. It
finds each one's rollout under the sessions folder the host reports, and reads its clock
when the session is new, when the rollout or the folder changes, when the drift record
changes, and when the last read was `unknown`. A model on a measured row, such as
`gpt-5.6-sol`, is read with a read-only copy of the lifetimes comms' daemon learns, and
with the shipped number where nothing learns. A session from a Codex whose rollout holds
anything the reader doesn't know (line 1 keys or line kinds sessions doesn't list) reads
`unknown`, so nothing acts on it, and `moxi cache read SESSION --harness codex --source
PATH` says why. On Codex, keep-warm works on a headless launch with a comms name;
recycle on expiry acts on no launch the launcher makes. With a launcher that doesn't know
`api.TIMED_HEADLESS_HARNESSES`, neither setting is offered on Codex. With a turns whose
Codex host reports no sessions folder, a Codex session has a record with no clock, so
`keep_warm` is taken at launch and never acts. On `gpt-5.6-sol` and
`gpt-5.6-terra`, once a session has started a subagent, recycle on expiry no longer acts
on it and keep-warm no longer nudges it for its own subagent; open holds and the agents it
directs still keep it warm.

The watcher watches every Claude account in the core's accounts list (`moxi config
moxi`, the `accounts` setting): it reads each account's sessions folder and runs `claude
agents --json` once per account, with that account's `CLAUDE_CONFIG_DIR`, and finds each
session's transcript under its account's projects folder first. Each clock record names
its account (`account`). With no rows, the one account is the folder the watcher's own
`CLAUDE_CONFIG_DIR` (or `~/.claude`) names. One account whose list can't be read never
blinds the others: its sessions' records are kept as they stood, so they show dim, and
the page, `moxi cache doctor` and `moxi doctor` name the account and why.

With turns installed, the watcher also names each live Claude session that has no clock
and runs in a folder no watched account has, so nothing keeps it warm and nothing clears
or compacts it at expiry: `moxi cache doctor` and `moxi doctor` warn with the session and
its folder. Add the folder to the accounts list to cover it. A session whose folder can't
be read is named once its process is 30 minutes old. `api.uncovered()` gives the same
sessions to other modules, and None while the watcher isn't reading; `api.uncovered_fix`
and `api.claude_dir_words` give the fix and folder words for them, so a row that names some
says what cache's does. A Claude session in an
unlisted folder that turns doesn't list either is one the watcher can't know of.

The watcher also writes its reading, `watch.json` beside the clock records, after every
tick: when it last ticked, when it last listed Claude Code's live sessions, each account
whose list it could not read and each session no account covers. Its page and `moxi cache
doctor` read it to say whether the watcher is reading, running but not listing, or
stopped, and when. A watcher started before cache 0.1.5 writes no reading
until it restarts; until then the page and doctor judge it by the clock records alone.

`moxi doctor` runs cache's health check for the watcher while its unit is active, the
row `daemon watch health`. It fails when the watcher has stopped or can't list Claude
Code's sessions, and when two or more live sessions whose process started 30 minutes ago
or more all have no clock, so the timer asks nothing about any of them; one such session
alone warns. A session whose missing clock is its model's or its host's doing takes no
part: a `no-cache` one (a model with no lifetime row, or a free one), an OpenCode one
that reads `unknown` (its host reported no database or model) and a Codex one that reads
`unknown`; `moxi cache read` shows each one's code. Stopping the watcher, or uninstalling
cache, also stops keep-warm and recycle on expiry for OpenCode and Codex launches, and
the fix the row gives says so. Where Claude Code isn't used, the row passes while a hosted
OpenCode or Codex session is live and fails, not reading, while none is. It warns too
when the watcher has been active over 10 minutes and has written no reading, when it can't
list one account's sessions, and when a live Claude session is in no watched account; such
a session never makes the row fail. It reads only the reading, the clock records and the unit's state.

The timer starts each ask detached, through the core, so it outlives the watcher: a stop
or restart of the watcher's unit leaves the asks it started running. Each ask writes its
output to a file of its own under cache's state folder, `asks/` in it, made before it
runs; an ask that wrote nothing leaves no file, a file keeps its last 256 KiB, and the
newest 32 are kept. When the watcher sees an ask end, it writes the ask's exit status to
`timer.jsonl` in the same state folder and copies the file's last 4 KiB into its own log,
each line prefixed with the subscriber and the session: the systemd journal on Linux, the
launch agent's log file on macOS, the core gate's `watch.log` on Windows. A subscriber
writes for an act, the start of a block and a fault, and nothing when it has nothing to
do, so that log carries what a person should read. A watcher stopped with its cleanup writes a `timer.jsonl` line for
each ask still running. One stopped without it, as the Windows task's stop and a crash
stop it, logs nothing for an ask still running: that ask's own file is its record.

On Windows two kinds of subscription are refused when they load, each with its reason in
`moxi cache timers` and `moxi cache doctor`. One with `requires_env`, since it is checked
against the environment a session's process started with and Windows shows only its
current one; no subscription Moxi ships sets one. And one whose
`run[0]` is a `.cmd` or `.bat` file, since cmd.exe would read its words; a subscriber that
wants cmd.exe names it as `run[0]`, then `/c` and the batch file.

With the `ui` extra, cache's page in Moxi's browser shell lists each session that has a
clock record. Under its title, `Cache`, one line counts the warm and cold sessions and
those with no cache reading. The sessions are one boxed table, one line a session, with
the columns Session, State, Where, Last request and If cold (Where goes first on a narrow
window, and on a phone each row is a card). A row is named as the Sessions page names it,
by its typed name, else its folder and when it started, and never by its id. A mark
stands before each state: a filled dot for warm, a dashed ring for cold, a ring for no
clock time, and the amber diamond, with heavier words, for a warm session waiting with
nothing to keep it warm. The rows sit in two groups, `warm` and `cold`, each a heading
row with its count: warm rows say when they go cold, soonest first; cold rows say since
when, most recent first. The chevron at a row's end opens it in place. With no session
yet, the section holds the empty state in a frame of its own. A row turns cold at its
time with no new read. Every time it shows follows the core's time zone and clock settings, as the CLI's times do.
Sessions whose record holds no clock time sit behind one line at the foot of the list.
Opened, a row shows its last request and its cold time to the second, the time left or
since, the lifetime in words, a line saying when an old record was last rewritten, its
harness, model, start and folder, a link to the session on the Sessions page when
sessions holds it, and `Copy id`. The foot says when the records were last read and
links to cache's settings. When the watcher is not reading, a box above the sessions says
so and, when it has stopped or never ran, gives the command that starts it; when it can't
list one account's sessions, the row names that account. The page says nothing it did
not read: a fact that is missing is not drawn. The chip, one session's cache age, stays
offered to other pages.

Where the launcher module is installed, the page also reads launcher's `/api/running` and
`/api/state` when it opens and when its tab is shown again, and at the desk follows
launcher's topics `running` and `sessions`. A row that a running launch holds (the same
harness and session id) is named by the launch where no name was typed for it, and where
it runs leads its first line: `slot 4 · atlas-api`, `terminal · kestrel-web`. While its
cache is warm, launcher's keep-warm case speaks for it: `kept warm while 1 agent works`
when something keeps it warm; when it waits on other agents with nothing keeping it warm,
`goes cold at <time>` and `waiting on 2 agents`, the row first among the warm ones, a
warning with nothing to press: keep-warm is set when a session is launched. Opened, its
`Session` line gives the effort it was launched with, and a `Keep warm` line says whether
keep-warm is on and what it holds for. Where launcher gives a warm row's next keep-alive
(`next_keep_alive_at`, set while keep-warm covers the session), line two ends in it, in
place of the cost: `next keep-alive 19:49`, or `next keep-alive due` once that time has
come, since keep-warm then nudges at its next ask, within about two minutes. Where it gives
none, nothing is drawn for it.

Where the usage module is installed, the page reads usage's `/api/session` for each
session with a clock time (again when its last request moves, when the tab is shown and
every 60 seconds) and usage's `/api/prices` for those sessions' models. Line two then ends
in what going cold costs, `about $0.57 to re-read if cold` (on a cold row, `… to re-read
on its next turn`), and an opened row has an `If cold` line, the tokens its next turn
re-reads and what that costs cold or warm, with a `Usage` link to the session on usage's
page. The cost is the session's context times the model's cache-write price for the
lifetime its record counts; where usage has no context, model or price for it, no cost is
drawn.

Without launcher or usage, or while one of their reads fails, that module's pieces are not
drawn, nothing stands in their place, and the page reads as it does without them.

The clock reads a Claude session's main conversation only: a subagent writes its own
file, so a subagent's work never moves it. A module that needs to know whether a subagent
has made a request since reads `moxi_cache.api.last_requests(harness, session_id)`: the
time of the main conversation's newest request and of each subagent's, or `unknown` with a
reason when a transcript or the subagents' folder can't be read, or a file holds lines
that will not parse and no request. A session with no subagents reads with none. It
writes nothing. For a Codex thread (`cache_source` its sessions folder) the main
thread's time is the clock's request, read by the clock's rule, and each subagent thread
the rollout's spawn items name, at any depth, gives the newest request in its own
rollout; a line the reader doesn't recognise, a split or compressed rollout, or a spawn
sessions can't follow reads `unknown`. It looks up no lifetime, so a model with no row
gives its times too.

A read goes back at most 64 MB (and one 64 KB block) from a transcript's end. Where every
request of the main conversation in that stretch is one Claude Code made up itself, as it
does for each turn of a session a usage limit has stopped, the session reads `unknown`,
code `limit-blocked`, with since when. Where the stretch holds no request, the code is
`scan-limit` and the reason says how much was read. A reason also names a line that would
not parse, by its byte offset, size and kind.

Its settings are `claude.ttl_s`, `lifetime` (your own lifetime table rows),
`watch.tick_s`, `segment.warn_before_s` and `timer.subscriber`; `moxi config cache` shows
them.

`timer.subscriber` names programs the watcher starts by itself, so a change of it is the
operator's. Their own `moxi config set cache timer.subscriber ...` (`--add` and
`--remove` too) or `unset`, at their terminal or on a Settings page they signed in from
it, goes through at once. A run from anywhere else, an agent's among them, asks their
approval of that exact change and writes nothing; after their yes, the same command with
`--request ID` makes it once. A config file written by hand is not judged.

A lifetime row, shipped or your own, names a harness (`codex` or `opencode`), a provider,
its models, and either `seconds` with an `anchor` or `charge = "free"`. It also needs a
`source` (the provider's documentation that promises the number) or a `basis` (why the
number is counted where no source promises it), and a `checked` date. `evidence` and
`note` are optional. Your row adds a model the shipped table has no row for and never
overrides one. While any row is one the loader can't vouch for, every Codex and OpenCode
read is `unknown`, and `moxi cache doctor` names the row. A row written before cache 0.1.4 may
say `ruling` for `basis`; it is read the same.

## Install

Windows, macOS or Linux, Python 3.12 or later, and [uv](https://docs.astral.sh/uv/).

```sh
uv tool install moxi
moxi install cache
moxi cache doctor
```

If you already have Moxi, skip the first line. Run a second time, `uv tool install moxi`
takes out every module you added.

`moxi install cache` brings sessions with it, and `moxi install cache --with ui` adds the
browser page. `moxi cache doctor` then shows the watcher's unit and its state. `moxi
uninstall cache` stops and removes the unit and takes cache out of the `moxi` tool. It
keeps cache's config and state under the core's uninstall rules, as for any module: cache
declares no store, so `--purge` removes only the core's own stores for it (the gate's
logs and the doctor's `doctor.json`) and cache's `setup.json` entry. The core's README,
at
[CodeManEthan/moxi](https://github.com/CodeManEthan/moxi/tree/main/packages/moxi), covers
the `moxi` command and how `moxi install` works; the repository's README lists the other
modules.

## Dependencies

`moxi`, Moxi's core, and `moxi-sessions`. Two optional extras: `ui` shows cache's panel
and its chip in the browser UI shell (`moxi install cache --with ui`), and `turns` gives a
clock to the sessions Moxi turns hosts, such as a headless Claude Code session, which
`claude agents` does not list (`moxi install cache --with turns`). The watcher lists
live sessions with Claude Code's `claude agents --json`, so it needs `claude` on PATH or
at Claude Code's install place under your home, `~/.local/bin/claude` (`claude.exe` on
Windows), as the core finds it (`moxi.harnesses.binary`). With turns installed, each tick
that asks for an account's list also calls
`turns.sessions()`, which probes every live turns endpoint and sweeps dead ones in turns'
runtime folder, and adds each Claude session it lists that `claude agents` did not.
turns' list also gives the OpenCode sessions its OpenCode host runs, each with the
database and default agent's model the host read from OpenCode; the watcher keeps their
records from turns' list alone, whether or not `claude agents` can be read, and reads
each one's clock when the database or its `-wal` file changes, when its last read was
`unknown`, or at least every third tick. turns' list also gives the Codex sessions its
Codex host runs, each with the `sessions` folder of the Codex home the host's app-server
uses, and the watcher keeps their records from turns' list alone too. `api.TIMED_HARNESSES`
names the harnesses the watcher times, `claude` and `opencode`, and
`api.TIMED_HEADLESS_HARNESSES` the ones it times too whose cache settings a launcher may
offer only where it refuses them on a launch with a window, `codex`. `api.STORES`
names the kinds of session store, beyond each harness's own, whose clock a read gives:
`opencode-2`, OpenCode 2's store, where the last request is the newest assistant
message's and counts from its creation; a host that names its session's store compares
it with that list, and an older cache that has no `STORES` lists none. Its
unit is written by the core, so it needs a supervisor the core writes units for: a
systemd user manager on Linux, launchd on macOS or Task Scheduler on Windows.

## License

MIT. See [LICENSE](https://github.com/CodeManEthan/moxi/blob/moxi-cache-v0.1.10/packages/cache/LICENSE).
