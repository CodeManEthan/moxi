# Changelog

## 0.1.0 (unreleased)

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
