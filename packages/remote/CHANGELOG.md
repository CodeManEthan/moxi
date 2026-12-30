# Changelog

## Unreleased

- The sweep timer's doctor row says what is wrong in one plain sentence, and whether
  the fault is this machine's timer or record or a machine the pass could not sweep.
  Its remedy comes as words, with `moxi install remote` or `moxi remote sweep` to copy
  apart from them. A pass that failed and is also over 2 hours old names both.
- remote's announcement gains its short line for the Modules page, and the hourly
  sweep timer a title and a purpose for the services page. The timer's unit file and
  digest stay the same. remote now announces 6.
- Use a nine-character work folder name on every far machine, so longer job labels
  leave room for the command's paths. Keep the full label in the marker and run output.
- Remove remote's session start text, start count entry and `turns` extra. machines
  gets the `moxi remote run` instructions through remote's interface 1. A preset
  naming `machines` in `start_text_off` now gets no text on the machines.
- Answer turns' start count: `moxi_remote.start:preview`, in the group
  `moxi.turns.start_previews`, gives the start line the session's start would get and
  changes nothing. It needs a turns of interface 16 and gives nothing without one.

## 0.1.1 (2026-12-24)

- Stop a run before it unpacks its tree when the far disk would keep less free than the
  new `run.min_free_gib` (default 1 GiB, 0 turns the look off), with exit 125 and words
  that say what is free, what is needed and what to do.
- Add `sweep.prune_uv_cache`, off by default: each sweep by hand or by the hour then
  deletes uv's editable builds on the far machine and runs `uv cache prune`, while no run
  there is live and no other uv holds the cache, and says how much came free.
- Programs start with the environment the command was given.
- Stop reading the worktree when git gives no answer in five minutes; a git that hung
  held `moxi remote run` for ever. Say "is not in a git worktree" only where git finds no
  repository. A git that failed, was ended or could not start is said to be that, with all
  git wrote. A `GIT_DIR` in the shell no longer decides which files are shipped. A
  worktree whose own path is not UTF-8 can be shipped.
- Start the command of a run on Linux and macOS in the far shell's foreground, with
  SIGINT and SIGQUIT as that shell has them. It started with both ignored, so a test
  that ends a process by an interrupt failed through the runner.
- Name a run's far folder, and the `job` line of its marker, for the run's own job. A
  start beside another job's marked folder could take that job's name. The near side
  refuses a far folder named for another job.
- Write the sweep's first-seen file through a name of each sweep's own, and never stop a
  run when that file can't be written or renamed. Two runs that start at once on one
  Windows machine no longer refuse one another with exit 125, and a later sweep removes
  the file a killed sweep left.
- Add a stale-work sweep each hour, off until `sweep.enabled` is true. It runs on the
  sending machine through the core's timer writer and installs nothing on the far ones.
  `moxi doctor remote` reports missing targets, stale passes and machines that could not be
  swept.

## 0.1.0 (2026-12-18)

- Add `moxi remote run`: ship a git worktree or an empty tree to a recorded machine,
  stream one command's output, and return its exit status.
- Keep each run's temporary files in its marked work directory and remove the directory
  when the command ends, times out, loses its sender or is interrupted here.
- Sweep stale marked run directories at the start of each run. Guard the configured
  `work_dir` here and on the far machine, and never follow links or reparse points.
- Add `moxi remote sweep [NAME]... [--dry-run]`: sweep the named machines, or every
  machine holding a role of the new `sweep.roles` setting, and print one line per
  machine naming what was removed, left live, left young or left as not marked.
- Drop a first-seen line that is cut short when the sweep reads it, so a half-written
  `moxi-sweep.seen` never ages a folder early.
- Add a turns start row naming `moxi remote run` for a live check on a test machine,
  with turns as an optional link.
- Load the far Windows PowerShell's Management and Utility modules from its own folder,
  so a far session never searches every module on `PSModulePath` for a cmdlet. On a
  host with many modules and no module cache that search spun for over 30 s before the
  session did anything.
- Extract a shipped tree on Windows with Windows' own `tar.exe`, not the first one on
  `PATH`: Git's GNU tar, first under its `sh`, read the drive letter as a remote host.
- Retry the removal of a Windows run's directory at the run's end for up to 15 s, so a
  process the run's job is still ending no longer leaves the directory behind.
- Ship each tree path part that is not ASCII to a Windows host under an ASCII stand-in
  name, and give it its real name once the far `tar.exe` is done. The `tar.exe` in
  Windows build 26100 skips a file whose name falls outside the host's ANSI code page.
  Linux and macOS hosts get the same tree as before.
- Ship a tree of any size to a Windows host. The far Windows PowerShell's own read of
  the session's stdin stopped receiving bytes now and then, most often past about 0.5 MB,
  and the run failed as a stalled tree; the far `tar.exe` now reads the tree from stdin
  itself, and the far side fails only after `SILENCE_S` with no byte read or written.
- Give up on the prepare step only after 120 s with no byte sent and no progress line
  received, not 120 s after the tree is sent; read the far output while the tree is
  sent, so it can never block the transfer. The far side writes a progress line at
  least every 5 s while its `tar` works, one large entry included.
- Keep a far command on Windows running past a minute while the near side stays
  connected. The far Windows PowerShell's read of the session's stdin was never woken by
  a heartbeat that arrived after it started, so every run lasting over `SILENCE_S` ended
  as lost with exit 255; Windows' own `findstr.exe` now reads the heartbeat, and a
  session whose heartbeat stops still ends after `SILENCE_S`.
