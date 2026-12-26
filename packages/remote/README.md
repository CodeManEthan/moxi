# moxi-remote

Run commands on recorded machines, with work directories that clean up even when the sender stops.

```
moxi remote run NAME [--job JOB] [--from DIR | --no-tree] [--env KEY=VALUE]...
                     [--system-temp] [--timeout-s N] (-- WORD... | --line TEXT)
moxi remote sweep [NAME]... [--dry-run]
```

`NAME` comes from `moxi machines`. The machine must use `reach = "ssh"`. The far side
needs its native shell and `tar`, but it needs no Python, Moxi or git.

By default, remote ships the tracked and unignored files of the git worktree containing
the current directory. Uncommitted and untracked files go too. Ignored files, build
output, `.git` and a tracked file deleted in the worktree stay here. `--from DIR` chooses
another directory inside a git worktree. `--no-tree` starts with an empty `tree`
directory. The directory alone decides the worktree, not a `GIT_DIR` set in the shell.

When git can't list the files, nothing is sent, and the refusal says which it was: the
directory is outside a git worktree, git failed there (with all it wrote), no git could be
started, or git gave no answer in five minutes.

A tree of any size ships; remote sets no limit on it. The far side gives up on a tree
only when no byte of it has arrived for 60 seconds (`SILENCE_S` in `far.py`), and says
the shipped tree stalled. While the far `tar` extracts, the far side reports progress,
and this side gives up on the prepare step only after 120 seconds with no byte sent and
no progress seen, never at a fixed time for the whole transfer. On Windows the far
`tar.exe` reads the tree from the session's stdin itself.

Words after `--` reach the far process as words, byte for byte; on Windows each word is
quoted on the program's command line by the C runtime's rules. A Windows `.cmd` or `.bat`
target is the exception: cmd reads its command line, and the C runtime leaves a word with
no space or quote bare, so `&` or `|` in such a word splits the command and `%NAME%`
expands. Send words like that to a `.cmd` or `.bat` target through `--line`, quoted for cmd
yourself. `--line` runs one
line in the far shell, for a pipeline or redirection. `--env KEY=VALUE` sets a value
there. In any word, line or environment value, `{work}` becomes the full work directory
on the far machine.

Unless `--system-temp` is set, the command gets `TMPDIR` on Linux and macOS, `TEMP` and
`TMP` on Windows, and `PYTEST_DEBUG_TEMPROOT` on every system inside its work directory.
The directory therefore takes the command's temporary files with it.

## Work directories

Each run uses `<work_dir>/<job>-<8 hex>`. The default `work_dir` is `~/moxi-work` on the
far machine. To choose another one for a recorded machine, edit the file printed by
`moxi config remote path`:

```toml
[machines.build-box]
work_dir = "/srv/tester/moxi-work"

[run]
min_free_gib = 1.0

[sweep]
age_hours = 24
enabled = false
prune_uv_cache = false
roles = ["test"]
```

Before a run unpacks its tree, the far side reads the free space on the disk that holds
`work_dir`. With less free than the shipped tree needs plus `run.min_free_gib` (the
archive and its unpacked files on Linux and macOS, the tree once on Windows, whose `tar`
reads it from the session), the run stops with exit 125 before it unpacks anything, and
says how much is free, how much it needs and what to do. `0` turns the look off, and a
far disk whose free space can't be read runs as before.

A work directory must end in `moxi-work`. It cannot be relative, a home directory or
filesystem root, an ancestor of the home directory, or a link or Windows reparse point.
Remote checks it here and checks its real path again on the far machine.

The first file in a run directory is `moxi-work.marker`. A sweep removes only a direct,
real directory carrying that marker and only after `sweep.age_hours`. It never follows a
link or reparse point. The sweep runs before each new run, so a later run removes stale
work left by an earlier sender that was killed.

The run session keeps its stdin open and sends a heartbeat every ten seconds. A command
runs as long as the near side stays connected: the minute is the time without a
heartbeat, not a limit on the command. If stdin ends, heartbeats stop for a minute, or
`--timeout-s` passes, the far script ends the command's process tree and removes the
directory. On Windows the command runs in a kill-on-close job object, and Windows' own
`findstr.exe` reads the heartbeat from the session's stdin, in the same job. On Linux and macOS the script ends descendants and processes
that still use the directory. Linux also finds descendants that re-parented themselves
by the run tag in their environment.

The command's output streams back unchanged. Remote writes its own two status lines to
stderr. Its exit status is the command's, whatever the far account's login shell, or 124
for the far time limit, 125 for a remote failure before the command starts, 130 for an
interrupt here (Ctrl-C or SIGTERM), and 255 when the session ended without a command
result.

## Sweeping

`moxi remote sweep NAME...` sweeps the named machines. With no name it sweeps every
machine reached by ssh that holds a role listed in `sweep.roles` (default `["test"]`).
It sends the same far script as a run's start sweep and prints one line per machine:

```
build-box: removed job-1a2b3c4d, by-hand-job (made by hand); left live long-job-9f8e7d6c; left young job-5e6f7a8b; not marked: left old-proof
```

A line can name what was removed, what was left live (a process still uses it), what was
left young (under `sweep.age_hours`), what was first seen now (its `made` could not be
read), what is not marked and so is never touched, and links, which are never followed.
A machine that could not be swept gets `not swept:` with the reason and a fix. A machine
with no `work_dir` yet has nothing to sweep. The command exits 0 when every machine was
swept and 1 when one was not or a name was refused.

`--dry-run` names what would go and changes nothing: it removes, renames and records
nothing, so it never starts a folder's first-seen clock. On Windows the test for a held
folder is the rename that starts its removal, so a dry run there lists an old folder as
`would remove` even when a process holds it.

Set `sweep.enabled = true` to run one sweep here each hour. The timer reaches the same
machines as a bare `moxi remote sweep`; it installs nothing on them. Each pass records
its time and one line per machine in remote's state directory. `moxi doctor remote`
warns when the switch has no target, the last pass is over two hours old, or a pass could
not reach a machine. An unreachable machine does not fail the local timer run.

With the timer off, a stale folder stays until a sweep meets it past
`sweep.age_hours`: at the next run on that machine, or a hand sweep. With the hourly
timer on and the sending machine running, it stays for at most `sweep.age_hours` plus
one hour.

### What runs leave in uv's cache

A run whose command uses uv leaves entries in the far machine's uv cache: one editable
build under `sdists-v*/editable` for each folder a workspace package was built from, which
is a new folder each run, and each keeps its copy in `archive-v0`. `uv cache prune`
removes none of them on its own. A run cut off by its time limit also leaves uv's build
folders, which a prune removes.

With `sweep.prune_uv_cache = true`, each `moxi remote sweep` and each hourly sweep clears
them after its stale work: in the folder `uv cache dir` names on the far machine, it
deletes the entries under `sdists-v*/editable`, then runs `uv cache prune`. The sweep at a
run's start never does. The machine's line says how many builds went and how much came
free. The sweep touches nothing else in the cache by hand, follows no link or reparse
point, never passes `--force`, and does nothing while a run's folder in `work_dir` may
still be in use (a marker naming no process, or one that still runs) or while another uv
holds the cache: the next sweep tries again. With no uv there (on `PATH`, or
`~/.local/bin`), or a cache with no `sdists-v*/editable` folder, it does nothing and fails
nothing. `--dry-run` says what it would remove and changes nothing.

### Folders marked by hand

A sweep removes a folder you made by hand in `work_dir` the same way, when it holds a
regular file `moxi-work.marker` with these lines, written before anything else goes in:

```
tool=moxi remote run
job=<the folder's name>
made=<the far machine's UTC time, YYYY-MM-DDTHH:MM:SSZ>
by=hand
```

The sweep names such a folder as made by hand. A folder without the marker is never
removed.

### Age and the first-seen file

A folder's age comes only from its marker's `made` line, never from a file time. A
`made` that is missing, unreadable or more than 10 minutes ahead of the far clock ages
from the first sweep that saw it, recorded in `work_dir/moxi-sweep.seen`. Each sweep
writes that file through a name of its own, `moxi-sweep.seen.<pid>.<random>.new` with the
process id of the far shell, and renames it into place, so two sweeps at once never write
the same file; the later rename wins, and a line only the other sweep wrote is lost. A
file that can't be written or renamed doesn't stop the run: the sweep says so on stderr
and leaves no such file. One left by a sweep that was killed is never taken for a run's
folder, and a later sweep removes it once the process its name holds has ended; a
`moxi-sweep.seen.new` left by an earlier version is removed at the next sweep. A folder
of either name is left alone. A sweep drops a line that is cut short or otherwise wrong
when it next reads the file, and that folder's age starts again from then. A lost line
only keeps a folder longer.

## Start line

With the turns module installed, remote registers a start row. Each session's start
then reads one line naming `moxi remote run` for a live check on the record's test
machines (role `test`, reached by ssh). turns reads it only while `remote` is on its
start list, `start.order`. The line is absent when no test machine is recorded.

turns' start count asks remote for this line before a launch (the group
`moxi.turns.start_previews`, with a turns of interface 16). Asking changes nothing: it
reads machines' record, writes nothing, starts no program and asks no machine.
