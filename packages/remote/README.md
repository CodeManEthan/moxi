# moxi-remote

Run commands on recorded machines, with work directories that clean up even when the sender stops.

```
moxi remote run NAME [--job JOB] [--from DIR | --no-tree] [--env KEY=VALUE]...
                     [--system-temp] [--timeout-s N] (-- WORD... | --line TEXT)
```

`NAME` comes from `moxi machines`. The machine must use `reach = "ssh"`. The far side
needs its native shell and `tar`, but it needs no Python, Moxi or git.

By default, remote ships the tracked and unignored files of the git worktree containing
the current directory. Uncommitted and untracked files go too. Ignored files, build
output, `.git` and a tracked file deleted in the worktree stay here. `--from DIR` chooses
another directory inside a git worktree. `--no-tree` starts with an empty `tree`
directory.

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

[sweep]
age_hours = 24
```

A work directory must end in `moxi-work`. It cannot be relative, a home directory or
filesystem root, an ancestor of the home directory, or a link or Windows reparse point.
Remote checks it here and checks its real path again on the far machine.

The first file in a run directory is `moxi-work.marker`. A sweep removes only a direct,
real directory carrying that marker and only after `sweep.age_hours`. It never follows a
link or reparse point. The sweep runs before each new run, so a later run removes stale
work left by an earlier sender that was killed.

The run session keeps its stdin open and sends a heartbeat every ten seconds. If stdin
ends, heartbeats stop for a minute, or `--timeout-s` passes, the far script ends the
command's process tree and removes the directory. On Windows the command runs in a
kill-on-close job object. On Linux and macOS the script ends descendants and processes
that still use the directory. Linux also finds descendants that re-parented themselves
by the run tag in their environment.

The command's output streams back unchanged. Remote writes its own two status lines to
stderr. Its exit status is the command's, whatever the far account's login shell, or 124
for the far time limit, 125 for a remote failure before the command starts, 130 for an
interrupt here (Ctrl-C or SIGTERM), and 255 when the session ended without a command
result.
